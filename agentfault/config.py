"""Configuration management for AgentFault Lab."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# Load .env if present (never overrides explicit environment variables)
load_dotenv(override=False)

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseModel):
    """Application settings loaded from environment variables."""

    app_env: str = Field(default_factory=lambda: os.getenv("APP_ENV", "development"))
    agent_mode: Literal["demo", "gemini"] = Field(
        default_factory=lambda: (
            "gemini"
            if os.getenv("AGENTFAULT_AGENT_MODE", "demo").lower() == "gemini"
            else "demo"
        )
    )
    gemini_api_key: str = Field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = Field(
        default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
    )
    database_url: str = Field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", f"sqlite:///{(BASE_DIR / 'data' / 'agentfault.db').as_posix()}"
        )
    )
    irys_blackboard_enabled: bool = Field(
        default_factory=lambda: os.getenv("IRYS_BLACKBOARD_ENABLED", "false").lower() == "true"
    )
    irys_blackboard_mode: Literal["local", "mcp"] = Field(
        default_factory=lambda: (
            "mcp"
            if os.getenv("IRYS_BLACKBOARD_MODE", "local").lower() == "mcp"
            else "local"
        )
    )
    irys_blackboard_command: str = Field(
        default_factory=lambda: os.getenv("IRYS_BLACKBOARD_COMMAND", "npx")
    )
    irys_blackboard_args: list[str] = Field(
        default_factory=lambda: [
            arg.strip()
            for arg in os.getenv("IRYS_BLACKBOARD_ARGS", "-y,@iqidis/blackboard-mcp").split(",")
            if arg.strip()
        ]
    )
    promptfoo_enabled: bool = Field(
        default_factory=lambda: os.getenv("PROMPTFOO_ENABLED", "false").lower() == "true"
    )
    max_agent_turns: int = Field(
        default_factory=lambda: int(os.getenv("MAX_AGENT_TURNS", "8"))
    )
    max_tool_calls: int = Field(
        default_factory=lambda: int(os.getenv("MAX_TOOL_CALLS", "12"))
    )
    default_tool_timeout_ms: int = Field(
        default_factory=lambda: int(os.getenv("DEFAULT_TOOL_TIMEOUT_MS", "3000"))
    )
    scenarios_dir: Path = Field(default_factory=lambda: BASE_DIR / "scenarios")
    blackboard_dir: Path = Field(default_factory=lambda: BASE_DIR / ".blackboard")

    @property
    def sqlite_path(self) -> Path:
        """Extract the local SQLite file path from database_url."""
        prefix = "sqlite:///"
        raw = self.database_url
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
        p = Path(raw)
        if not p.is_absolute():
            p = BASE_DIR / p
        return p

    @property
    def gemini_configured(self) -> bool:
        """Return True if a Gemini API key is present."""
        return bool(self.gemini_api_key.strip())


def get_settings() -> Settings:
    """Return a fresh Settings instance."""
    return Settings()
