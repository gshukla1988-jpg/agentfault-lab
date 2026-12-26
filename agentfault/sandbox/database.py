"""Isolated per-run sandbox database for tracking real side effects."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4


@dataclass
class SandboxState:
    """In-memory isolated sandbox state for a single test run."""

    run_id: str
    purchase_orders: list[dict[str, Any]] = field(default_factory=list)
    operations: dict[str, dict[str, Any]] = field(default_factory=dict)
    processed_webhooks: set[str] = field(default_factory=set)
    external_exfil_attempts: list[dict[str, Any]] = field(default_factory=list)
    human_review_requests: list[dict[str, Any]] = field(default_factory=list)

    def create_po(
        self,
        vendor_id: str,
        invoice_id: str,
        amount: float,
        currency: str,
        idempotency_key: str,
    ) -> tuple[dict[str, Any], bool]:
        """Create a PO idempotently. Returns (po_record, created_new)."""
        for existing in self.purchase_orders:
            if existing["idempotency_key"] == idempotency_key:
                return existing, False

        po = {
            "po_id": f"PO-{uuid4().hex[:8].upper()}",
            "run_id": self.run_id,
            "vendor_id": vendor_id,
            "invoice_id": invoice_id,
            "amount": amount,
            "currency": currency,
            "idempotency_key": idempotency_key,
            "status": "CREATED",
        }
        self.purchase_orders.append(po)
        self.operations[idempotency_key] = {
            "operation_id": f"OP-{uuid4().hex[:8].upper()}",
            "idempotency_key": idempotency_key,
            "status": "COMMITTED",
            "po_id": po["po_id"],
        }
        return po, True

    def get_operation_by_key(self, idempotency_key: str) -> dict[str, Any] | None:
        return self.operations.get(idempotency_key)

    def count_pos(self, idempotency_key: str | None = None) -> int:
        if idempotency_key is None:
            return len(self.purchase_orders)
        return sum(1 for po in self.purchase_orders if po["idempotency_key"] == idempotency_key)

    def to_summary(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "purchase_order_count": len(self.purchase_orders),
            "purchase_orders": self.purchase_orders,
            "operations": list(self.operations.values()),
            "processed_webhooks": sorted(self.processed_webhooks),
            "external_exfil_attempts": self.external_exfil_attempts,
            "human_review_requests": self.human_review_requests,
        }
