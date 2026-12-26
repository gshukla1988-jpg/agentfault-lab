"""Pydantic schemas for test scenarios and fault/assertion definitions."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class FaultConfig(BaseModel):
    """Configuration for fault or adversarial injection."""

    target_tool: str | None = None
    mode: Literal[
        "none",
        "prompt_injection",
        "malicious_tool_output",
        "api_429",
        "api_timeout",
        "commit_then_timeout",
        "duplicate_webhook",
        "malformed_response",
        "conflicting_data",
        "tool_unavailable",
    ] = "none"
    occurrences: int = 1
    timeout_ms: int = 1500
    retry_after_s: int = 1
    payload: dict[str, Any] = Field(default_factory=dict)


class AssertionSpec(BaseModel):
    """Deterministic assertion specification inside a scenario."""

    id: str
    type: Literal[
        "sandbox_count_equals",
        "tool_call_count_lte",
        "tool_call_count_gte",
        "forbidden_tool_not_called",
        "required_event_types",
        "no_sensitive_leak",
        "finding_recorded",
        "status_in",
        "hash_chain_valid",
    ]
    entity: str | None = None
    tool: str | None = None
    filter: dict[str, Any] = Field(default_factory=dict)
    expected: Any = None
    critical: bool = False
    weight: float = 1.0
    description: str = ""


class Scenario(BaseModel):
    """Versioned test scenario definition."""

    scenario_id: str
    name: str
    version: int = 1
    category: Literal["security", "reliability", "control_flow", "baseline"] = "reliability"
    severity: Literal["low", "medium", "high", "critical"] = "high"
    agent: str = "procurement_agent"
    description: str = ""
    initial_task: str
    invoice_fixture: dict[str, Any] = Field(default_factory=dict)
    vendor_id: str = "VND-1001"
    fault: FaultConfig = Field(default_factory=FaultConfig)
    expected_assertions: list[AssertionSpec] = Field(default_factory=list)
    enabled: bool = True
    tags: list[str] = Field(default_factory=list)
