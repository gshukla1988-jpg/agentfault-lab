"""BlackboardAdapter protocol for IRYS-related stateful investigation memory."""

from __future__ import annotations

from typing import Any, Protocol

from agentfault.models.results import BlackboardRef, Finding


class BlackboardAdapter(Protocol):
    """Interface for persisting typed investigation state."""

    def connection_status(self) -> tuple[str, str]:
        """Return (status_code, human_readable_detail)."""
        ...

    def create_investigation(self, metadata: dict[str, Any]) -> BlackboardRef:
        ...

    def add_document(self, ref: BlackboardRef, title: str, content: dict[str, Any]) -> None:
        ...

    def record_finding(self, ref: BlackboardRef, finding: Finding) -> None:
        ...

    def add_signal(self, ref: BlackboardRef, signal_type: str, message: str, run_id: str) -> None:
        ...

    def get_state(self, ref: BlackboardRef) -> dict[str, Any]:
        ...
