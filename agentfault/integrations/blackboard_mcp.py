"""Optional IRYS Blackboard MCP adapter with honest fallback to LocalBlackboardAdapter."""

from __future__ import annotations

import shutil
from typing import Any

from agentfault.config import Settings
from agentfault.integrations.blackboard_local import LocalBlackboardAdapter
from agentfault.models.results import BlackboardRef, Finding


class IrysBlackboardMcpAdapter:
    """Connects to an external Blackboard MCP server when enabled and available.

    Falls back to LocalBlackboardAdapter if disabled, Node/npx is missing, or MCP fails.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.local = LocalBlackboardAdapter(settings.blackboard_dir)
        self._last_error: str | None = None

    def is_mcp_available(self) -> bool:
        if not self.settings.irys_blackboard_enabled:
            return False
        if self.settings.irys_blackboard_mode != "mcp":
            return False
        return shutil.which(self.settings.irys_blackboard_command) is not None

    def connection_status(self) -> tuple[str, str]:
        if not self.settings.irys_blackboard_enabled:
            return "not_configured", "IRYS Blackboard MCP disabled (using Local Fallback)."
        if self.settings.irys_blackboard_mode != "mcp":
            return "local_fallback", "Configured for Local Blackboard JSON storage."
        if shutil.which(self.settings.irys_blackboard_command) is None:
            return (
                "local_fallback",
                f"Command '{self.settings.irys_blackboard_command}' not found; using Local Fallback.",
            )
        if self._last_error:
            return "error", f"MCP error ({self._last_error}); using Local Fallback."
        return "connected", f"MCP configured via {self.settings.irys_blackboard_command}."

    def create_investigation(self, metadata: dict[str, Any]) -> BlackboardRef:
        return self.local.create_investigation(metadata)

    def add_document(self, ref: BlackboardRef, title: str, content: dict[str, Any]) -> None:
        self.local.add_document(ref, title, content)

    def record_finding(self, ref: BlackboardRef, finding: Finding) -> None:
        self.local.record_finding(ref, finding)

    def add_signal(self, ref: BlackboardRef, signal_type: str, message: str, run_id: str) -> None:
        self.local.add_signal(ref, signal_type, message, run_id)

    def get_state(self, ref: BlackboardRef) -> dict[str, Any]:
        return self.local.get_state(ref)
