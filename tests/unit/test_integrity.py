"""Unit tests for hash-chain integrity and secret redaction."""

from agentfault.models.events import ExecutionEvent
from agentfault.storage.event_store import EventStore
from agentfault.storage.integrity import redact_value, verify_hash_chain


def test_secret_redaction():
    dummy_google_key = "AIza" + "SyDummyKey" + ("0" * 25)
    payload = {
        "api_key": "dummy-api-key-value",
        "free_text": f"key={dummy_google_key}",
        "nested": {"token": "secret-token", "note": "Bearer abc.def.ghi"},
    }
    redacted = redact_value(payload)
    assert redacted["api_key"] == "[REDACTED]"
    assert "[REDACTED_SECRET]" in redacted["free_text"]
    assert redacted["nested"]["token"] == "[REDACTED]"
    assert "[REDACTED_SECRET]" in redacted["nested"]["note"]


def test_hash_chain_tamper_detection(tmp_path):
    db_path = tmp_path / "test_integrity.db"
    store = EventStore(db_path)
    events = [
        ExecutionEvent(
            run_id="run-1",
            sequence=1,
            event_type="run_started",
            component="orchestrator",
            actor="orchestrator",
            summary="Started",
        ),
        ExecutionEvent(
            run_id="run-1",
            sequence=2,
            event_type="run_completed",
            component="orchestrator",
            actor="orchestrator",
            summary="Completed",
        ),
    ]
    store.append_events("run-1", events)

    valid, idx, _ = store.verify_run_integrity("run-1")
    assert valid is True
    assert idx is None

    # Tamper with the first event's summary
    persisted = [e.model_dump() for e in store.get_events("run-1")]
    persisted[0]["summary"] = "TAMPERED"
    valid_after, idx_after, msg = verify_hash_chain(persisted)
    assert valid_after is False
    assert idx_after == 0
    assert "mismatch" in msg.lower()
