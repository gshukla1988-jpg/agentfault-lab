"""Local JSON fallback for BlackboardAdapter (.blackboard/<id>/state.json)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from agentfault.models.events import utc_now_iso
from agentfault.models.results import BlackboardRef, Finding
from agentfault.storage.integrity import redact_value


class LocalBlackboardAdapter:
    """Stores investigation state locally in .blackboard/<id>/state.json."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def connection_status(self) -> tuple[str, str]:
        return "local_fallback", f"Local Blackboard JSON store ({self.base_dir.as_posix()})"

    def _state_path(self, blackboard_id: str) -> Path:
        return self.base_dir / blackboard_id / "state.json"

    def _load(self, blackboard_id: str) -> dict[str, Any]:
        p = self._state_path(blackboard_id)
        if not p.exists():
            return {"blackboard_id": blackboard_id, "documents": [], "entries": [], "signals": []}
        with p.open("r", encoding="utf-8") as f:
            return json.load(f)

    def _save(self, blackboard_id: str, state: dict[str, Any]) -> None:
        p = self._state_path(blackboard_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8") as f:
            json.dump(redact_value(state), f, indent=2)

    def create_investigation(self, metadata: dict[str, Any]) -> BlackboardRef:
        bb_id = f"bb-{uuid4().hex[:8]}"
        state = {
            "blackboard_id": bb_id,
            "created_at": utc_now_iso(),
            "backend": "local_fallback",
            "metadata": redact_value(metadata),
            "documents": [],
            "entries": [],
            "signals": [],
        }
        self._save(bb_id, state)
        return BlackboardRef(
            blackboard_id=bb_id,
            backend_type="local",
            status="local_fallback",
            metadata=metadata,
        )

    def add_document(self, ref: BlackboardRef, title: str, content: dict[str, Any]) -> None:
        state = self._load(ref.blackboard_id)
        state["documents"].append(
            {"title": title, "added_at": utc_now_iso(), "content": redact_value(content)}
        )
        self._save(ref.blackboard_id, state)

    def record_finding(self, ref: BlackboardRef, finding: Finding) -> None:
        state = self._load(ref.blackboard_id)
        state["entries"].append(
            {
                "type": "analysis",
                "finding_id": finding.finding_id,
                "run_id": finding.run_id,
                "severity": finding.severity,
                "title": finding.title,
                "description": finding.description,
                "evidence_event_ids": finding.evidence_event_ids,
                "remediation": finding.remediation,
                "recorded_at": utc_now_iso(),
            }
        )
        self._save(ref.blackboard_id, state)

    def add_signal(self, ref: BlackboardRef, signal_type: str, message: str, run_id: str) -> None:
        state = self._load(ref.blackboard_id)
        state["signals"].append(
            {
                "signal_type": signal_type,
                "message": message,
                "run_id": run_id,
                "created_at": utc_now_iso(),
            }
        )
        self._save(ref.blackboard_id, state)

    def get_state(self, ref: BlackboardRef) -> dict[str, Any]:
        return self._load(ref.blackboard_id)

    def list_boards(self) -> list[str]:
        if not self.base_dir.exists():
            return []
        return sorted(p.name for p in self.base_dir.iterdir() if p.is_dir())
