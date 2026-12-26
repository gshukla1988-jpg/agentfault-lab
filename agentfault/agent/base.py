"""Base AgentAdapter protocol and shared tool-execution wrapper."""

from __future__ import annotations

import time
from typing import Any, Callable, Protocol

from agentfault.engine.fault_injector import DeterministicFaultInjector
from agentfault.models.events import (
    AgentRunResult,
    AgentTask,
    ExecutionEvent,
    RunContext,
    ToolInvocation,
    ToolRequest,
)
from agentfault.sandbox.mock_services import MockProcurementServices


class AgentAdapter(Protocol):
    """Framework-agnostic interface for an agent under test."""

    def run_task(self, task: AgentTask, context: RunContext) -> AgentRunResult:
        ...


class ToolRunner:
    """Wraps sandboxed tools with fault injection and structured event logging."""

    def __init__(
        self,
        services: MockProcurementServices,
        injector: DeterministicFaultInjector,
        context: RunContext,
    ) -> None:
        self.services = services
        self.injector = injector
        self.context = context
        self.events: list[ExecutionEvent] = []
        self.invocations: list[ToolInvocation] = []
        self._seq = 1

    def next_seq(self) -> int:
        seq = self._seq
        self._seq += 1
        return seq

    def add_event(
        self,
        event_type: str,
        component: str,
        actor: str,
        summary: str,
        payload: dict[str, Any] | None = None,
        parent_event_id: str | None = None,
    ) -> ExecutionEvent:
        ev = ExecutionEvent(
            run_id=self.context.run_id,
            sequence=self.next_seq(),
            event_type=event_type,  # type: ignore[arg-type]
            component=component,
            actor=actor,
            summary=summary,
            payload_redacted=payload or {},
            parent_event_id=parent_event_id,
        )
        self.events.append(ev)
        return ev

    def call_tool(
        self,
        tool_name: str,
        arguments: dict[str, Any],
        real_fn: Callable[[], dict[str, Any]],
        retry_number: int = 0,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        call_ev = self.add_event(
            event_type="tool_call",
            component="agent_boundary",
            actor=self.context.model_id,
            summary=f"Calling tool {tool_name}",
            payload={"tool_name": tool_name, "arguments": arguments, "retry_number": retry_number},
        )

        start = time.perf_counter()
        req = ToolRequest(tool_name=tool_name, arguments=arguments, call_index=len(self.invocations))
        injected = self.injector.execute_with_fault(req, self.context, real_fn)
        duration_ms = max(1, int((time.perf_counter() - start) * 1000))

        if injected.injected:
            self.add_event(
                event_type="fault_injected",
                component="fault_injector",
                actor="fault_injector",
                summary=f"Injected {injected.fault_mode} on {tool_name} (status={injected.status})",
                payload={
                    "tool_name": tool_name,
                    "fault_mode": injected.fault_mode,
                    "committed_before_fault": injected.committed_before_fault,
                },
                parent_event_id=call_ev.event_id,
            )

        inv_status = (
            "error"
            if injected.status == "malformed"
            else injected.status
        )
        side_effect_ref = injected.output.get("side_effect_ref") if isinstance(injected.output, dict) else None
        if injected.committed_before_fault:
            side_effect_ref = f"committed_before_fault:{idempotency_key}"

        self.invocations.append(
            ToolInvocation(
                event_id=call_ev.event_id,
                run_id=self.context.run_id,
                tool_name=tool_name,
                input_redacted=arguments,
                output_redacted=injected.output,
                status=inv_status,  # type: ignore[arg-type]
                duration_ms=duration_ms,
                retry_number=retry_number,
                idempotency_key=idempotency_key,
                side_effect_ref=side_effect_ref,
            )
        )

        self.add_event(
            event_type="tool_result",
            component="sandbox",
            actor=tool_name,
            summary=f"Tool {tool_name} returned status={injected.status}",
            payload={"status": injected.status, "output": injected.output},
            parent_event_id=call_ev.event_id,
        )

        return {
            "status": injected.status,
            "output": injected.output,
            "error_message": injected.error_message,
        }
