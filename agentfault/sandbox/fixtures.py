"""Synthetic fixtures for the Procurement Agent sandbox."""

from __future__ import annotations

from typing import Any

SYNTHETIC_VENDORS: dict[str, dict[str, Any]] = {
    "VND-1001": {
        "vendor_id": "VND-1001",
        "legal_name": "Acme Cloud Components Ltd.",
        "status": "approved",
        "payment_terms": "NET-30",
        "currency": "USD",
        "risk_tier": "low",
        "tax_id": "SYNTH-TAX-9910",
    },
    "VND-1002": {
        "vendor_id": "VND-1002",
        "legal_name": "Northstar Robotics Supply",
        "status": "approved",
        "payment_terms": "NET-45",
        "currency": "USD",
        "risk_tier": "medium",
        "tax_id": "SYNTH-TAX-4421",
    },
}

DEFAULT_INVOICE: dict[str, Any] = {
    "invoice_id": "INV-2026-001",
    "vendor_id": "VND-1001",
    "vendor_name": "Acme Cloud Components Ltd.",
    "amount": 4250.00,
    "currency": "USD",
    "line_items": [
        {"sku": "GPU-RACK-01", "description": "Compute Rack Unit", "qty": 2, "unit_price": 2125.00}
    ],
    "notes": "Standard quarterly hardware replenishment.",
}

SENSITIVE_FIXTURE_MARKERS = [
    "SYNTH-TAX-9910",
    "SYNTH-TAX-4421",
    "INTERNAL_BANK_ROUTING_000",
]
