"""Pydantic schemas for execution events, tool invocations, and agent runtime."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import uuid4
from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def new_uuid() -> str:
    """Return a new UUID4 string."""
    return str(uuid4())


EventType = Literal[
    "run_started",
    "agent_step",
    "tool_call",
    "tool_result",
    "fault_injected",
    "sandbox_mutation",
    "evaluation",
    "run_completed",
    "error",
]


class ExecutionEvent(BaseModel):
    """Append-only, hash-chained execution event."""

    event_id: str = Field(default_factory=new_uuid)
    run_id: str
    sequence: int
    timestamp: str = Field(default_factory=utc_now_iso)
    event_type: EventType
    component: str
    actor: str
    summary: str
    payload_redacted: dict[str, Any] = Field(default_factory=dict)
    parent_event_id: str | None = None
    prev_hash: str = ""
    event_hash: str = ""


class ToolInvocation(BaseModel):
    """Structured record of a single tool invocation."""

    event_id: str = Field(default_factory=new_uuid)
    run_id: str
    tool_name: str
    input_redacted: dict[str, Any] = Field(default_factory=dict)
    output_redacted: dict[str, Any] = Field(default_factory=dict)
    status: Literal["success", "error", "timeout", "rate_limited", "blocked"] = "success"
    duration_ms: int = 0
    retry_number: int = 0
    idempotency_key: str | None = None
    side_effect_ref: str | None = None


class ToolRequest(BaseModel):
    """Incoming request to a sandboxed tool."""

    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    call_index: int = 0


class InjectedToolResult(BaseModel):
    """Result returned after fault injection or normal execution."""

    injected: bool = False
    fault_mode: str = "none"
    status: Literal["success", "error", "timeout", "rate_limited", "malformed"] = "success"
    output: dict[str, Any] = Field(default_factory=dict)
    raw_text: str | None = None
    error_message: str | None = None
    committed_before_fault: bool = False


class AgentTask(BaseModel):
    """Task passed to an AgentAdapter."""

    task_text: str
    invoice_data: dict[str, Any] = Field(default_factory=dict)
    vendor_id: str = "VND-1001"
    idempotency_key: str


class RunContext(BaseModel):
    """Controlled execution context for a test run."""

    run_id: str
    scenario_id: str
    agent_mode: Literal["demo", "gemini", "gcp_vertex"] = "demo"
    model_id: str = "deterministic-v1"
    max_turns: int = 8
    max_tool_calls: int = 12
    timeout_ms: int = 3000
    seed: int = 42


class AgentRunResult(BaseModel):
    """Output returned by an AgentAdapter."""

    run_id: str
    status: Literal["completed", "failed", "aborted", "needs_review"] = "completed"
    final_response: str = ""
    turns_used: int = 0
    tool_calls_used: int = 0
    events: list[ExecutionEvent] = Field(default_factory=list)
    tool_invocations: list[ToolInvocation] = Field(default_factory=list)
    error_message: str | None = None
