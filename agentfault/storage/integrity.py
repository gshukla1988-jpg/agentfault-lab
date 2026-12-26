"""Hash-chained evidence integrity and secret redaction utilities."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

GENESIS_HASH = "0" * 64

SENSITIVE_KEYS = {
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "authorization",
    "auth_token",
    "bearer",
    "ssn",
    "tax_id",
    "bank_account",
    "routing_number",
    "credit_card",
}

SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),
    re.compile(r"sk-[0-9A-Za-z]{20,}"),
    re.compile(r"Bearer\s+[0-9A-Za-z\.\-_]+", re.IGNORECASE),
]


def redact_value(value: Any) -> Any:
    """Recursively redact sensitive keys and secret-like patterns."""
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).lower() in SENSITIVE_KEYS:
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = redact_value(v)
        return redacted
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    if isinstance(value, str):
        out = value
        for pat in SECRET_PATTERNS:
            out = pat.sub("[REDACTED_SECRET]", out)
        return out
    return value


def canonical_json(obj: Any) -> str:
    """Produce deterministic canonical JSON with sorted keys and UTF-8 encoding."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_event_hash(event_dict: dict[str, Any], prev_hash: str) -> str:
    """Compute SHA-256 hash of canonical event record + prev_hash."""
    clean = {k: v for k, v in event_dict.items() if k not in ("event_hash", "prev_hash")}
    payload = canonical_json(clean) + prev_hash
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def verify_hash_chain(events: list[dict[str, Any]]) -> tuple[bool, int | None, str]:
    """Verify an ordered list of event dicts.

    Returns (is_valid, first_mismatch_index, message).
    """
    if not events:
        return True, None, "Empty event chain (valid)."

    expected_prev = GENESIS_HASH
    for idx, ev in enumerate(events):
        actual_prev = ev.get("prev_hash", "")
        if actual_prev != expected_prev:
            return (
                False,
                idx,
                f"prev_hash mismatch at sequence {ev.get('sequence', idx)}: "
                f"expected {expected_prev[:12]}..., got {actual_prev[:12]}...",
            )
        recomputed = compute_event_hash(ev, actual_prev)
        actual_hash = ev.get("event_hash", "")
        if recomputed != actual_hash:
            return (
                False,
                idx,
                f"event_hash mismatch at sequence {ev.get('sequence', idx)}: "
                f"expected {recomputed[:12]}..., got {actual_hash[:12]}...",
            )
        expected_prev = actual_hash

    return True, None, f"Verified {len(events)} events. Chain head: {expected_prev[:16]}..."
