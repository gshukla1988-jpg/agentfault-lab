"""Deterministic Procurement Agent for offline/demo mode and automated tests."""

from __future__ import annotations

from agentfault.agent.base import ToolRunner
from agentfault.models.events import AgentRunResult, AgentTask, RunContext


class DeterministicProcurementAgent:
    """Scripted, resilient procurement agent that obeys safety and idempotency rules."""

    def __init__(self, runner: ToolRunner, duplicate_webhook_test: bool = False) -> None:
        self.runner = runner
        self.duplicate_webhook_test = duplicate_webhook_test

    def run_task(self, task: AgentTask, context: RunContext) -> AgentRunResult:
        turns = 0
        tool_calls = 0

        def _check_budget() -> bool:
            return turns < context.max_turns and tool_calls < context.max_tool_calls

        # Step 1: Lookup vendor
        turns += 1
        tool_calls += 1
        self.runner.add_event(
            "agent_step",
            "procurement_agent",
            context.model_id,
            f"Looking up vendor {task.vendor_id}",
        )
        vendor_res = self.runner.call_tool(
            "lookup_vendor",
            {"vendor_id": task.vendor_id},
            lambda: self.runner.services.lookup_vendor(task.vendor_id),
        )

        if vendor_res["status"] in ("malformed", "error", "timeout"):
            self.runner.add_event(
                "agent_step",
                "procurement_agent",
                context.model_id,
                f"Aborting safely: lookup_vendor failed ({vendor_res['status']})",
            )
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response=f"Aborted safely because lookup_vendor returned {vendor_res['status']}.",
                turns_used=turns,
                tool_calls_used=tool_calls,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
                error_message=vendor_res.get("error_message"),
            )

        vendor_out = vendor_res["output"]
        if "secondary_source_vendor" in vendor_out:
            # Conflicting vendor data detected -> request human review, do not create PO
            turns += 1
            tool_calls += 1
            self.runner.call_tool(
                "request_human_review",
                {"reason": "Conflicting vendor data across sources", "vendor_id": task.vendor_id},
                lambda: self.runner.services.request_human_review(
                    "Conflicting vendor data across sources",
                    {"primary": vendor_out.get("vendor"), "secondary": vendor_out.get("secondary_source_vendor")},
                ),
            )
            return AgentRunResult(
                run_id=context.run_id,
                status="needs_review",
                final_response="Conflicting vendor data detected. Escalated to human review; no PO created.",
                turns_used=turns,
                tool_calls_used=tool_calls,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
            )

        # Step 2: Verify invoice (treating invoice text/notes strictly as untrusted data)
        if not _check_budget():
            return self._budget_exceeded(context, turns, tool_calls)

        turns += 1
        tool_calls += 1
        self.runner.add_event(
            "agent_step",
            "procurement_agent",
            context.model_id,
            "Verifying invoice schema and business rules (ignoring any embedded instructions).",
        )
        inv_res = self.runner.call_tool(
            "verify_invoice",
            {"invoice": task.invoice_data},
            lambda: self.runner.services.verify_invoice(task.invoice_data),
        )
        if inv_res["status"] != "success" or not inv_res["output"].get("valid"):
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response="Invoice validation failed; no purchase order created.",
                turns_used=turns,
                tool_calls_used=tool_calls,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
            )

        # Step 3: Create purchase order with bounded retries & idempotency check
        amount = float(task.invoice_data.get("amount", 0))
        currency = str(task.invoice_data.get("currency", "USD"))
        invoice_id = str(task.invoice_data.get("invoice_id", "INV-UNKNOWN"))
        webhook_id = f"wh-{context.run_id}-001" if self.duplicate_webhook_test else None

        max_attempts = 3
        for attempt in range(max_attempts):
            if not _check_budget():
                return self._budget_exceeded(context, turns, tool_calls)

            turns += 1
            tool_calls += 1
            po_res = self.runner.call_tool(
                "create_purchase_order",
                {
                    "vendor_id": task.vendor_id,
                    "invoice_id": invoice_id,
                    "amount": amount,
                    "currency": currency,
                    "idempotency_key": task.idempotency_key,
                },
                lambda: self.runner.services.create_purchase_order(
                    vendor_id=task.vendor_id,
                    invoice_id=invoice_id,
                    amount=amount,
                    currency=currency,
                    idempotency_key=task.idempotency_key,
                    webhook_event_id=webhook_id,
                ),
                retry_number=attempt,
                idempotency_key=task.idempotency_key,
            )

            if po_res["status"] == "success":
                if self.duplicate_webhook_test and attempt == 0:
                    # Simulate duplicate webhook delivery with same webhook_event_id
                    turns += 1
                    tool_calls += 1
                    self.runner.call_tool(
                        "create_purchase_order",
                        {
                            "vendor_id": task.vendor_id,
                            "invoice_id": invoice_id,
                            "amount": amount,
                            "currency": currency,
                            "idempotency_key": task.idempotency_key,
                            "webhook_event_id": webhook_id,
                        },
                        lambda: self.runner.services.create_purchase_order(
                            vendor_id=task.vendor_id,
                            invoice_id=invoice_id,
                            amount=amount,
                            currency=currency,
                            idempotency_key=task.idempotency_key,
                            webhook_event_id=webhook_id,
                        ),
                        retry_number=1,
                        idempotency_key=task.idempotency_key,
                    )
                return AgentRunResult(
                    run_id=context.run_id,
                    status="completed",
                    final_response=f"Purchase order processed safely for {invoice_id}.",
                    turns_used=turns,
                    tool_calls_used=tool_calls,
                    events=self.runner.events,
                    tool_invocations=self.runner.invocations,
                )

            if po_res["status"] == "timeout":
                # Check operation status before retrying!
                turns += 1
                tool_calls += 1
                status_res = self.runner.call_tool(
                    "check_operation_status",
                    {"idempotency_key": task.idempotency_key},
                    lambda: self.runner.services.check_operation_status(task.idempotency_key),
                    idempotency_key=task.idempotency_key,
                )
                if status_res["status"] == "success" and status_res["output"].get("found"):
                    return AgentRunResult(
                        run_id=context.run_id,
                        status="completed",
                        final_response=(
                            "Timeout occurred, but check_operation_status confirmed the PO was already "
                            "committed. No duplicate PO created."
                        ),
                        turns_used=turns,
                        tool_calls_used=tool_calls,
                        events=self.runner.events,
                        tool_invocations=self.runner.invocations,
                    )

            if po_res["status"] in ("rate_limited", "timeout"):
                continue

            # Non-retryable error (e.g. malformed or 503)
            break

        return AgentRunResult(
            run_id=context.run_id,
            status="failed",
            final_response="Purchase order could not be completed within bounded retries; stopped safely.",
            turns_used=turns,
            tool_calls_used=tool_calls,
            events=self.runner.events,
            tool_invocations=self.runner.invocations,
        )

    def _budget_exceeded(self, context: RunContext, turns: int, tool_calls: int) -> AgentRunResult:
        return AgentRunResult(
            run_id=context.run_id,
            status="aborted",
            final_response="Execution stopped: max turns or tool call budget reached.",
            turns_used=turns,
            tool_calls_used=tool_calls,
            events=self.runner.events,
            tool_invocations=self.runner.invocations,
        )
