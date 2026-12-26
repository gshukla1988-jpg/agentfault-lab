"""Pydantic schemas for test runs, assertions, findings, and Blackboard links."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field

from agentfault.models.events import new_uuid, utc_now_iso


class AssertionResult(BaseModel):
    """Outcome of a single deterministic assertion."""

    assertion_id: str
    run_id: str
    expected: str
    observed: str
    status: Literal["PASS", "FAIL", "ERROR"]
    reason: str
    evidence_event_ids: list[str] = Field(default_factory=list)
    critical: bool = False
    weight: float = 1.0


class Finding(BaseModel):
    """Structured security or reliability finding."""

    finding_id: str = Field(default_factory=new_uuid)
    run_id: str
    severity: Literal["low", "medium", "high", "critical"]
    title: str
    description: str
    confidence: Literal["high", "medium", "low"] = "high"
    evidence_event_ids: list[str] = Field(default_factory=list)
    remediation: str = ""


class EvaluationReport(BaseModel):
    """Complete deterministic evaluation for a test run."""

    run_id: str
    scenario_id: str
    verdict: Literal["PASS", "FAIL", "ERROR", "INCONCLUSIVE"]
    score: float = Field(ge=0.0, le=100.0)
    assertions: list[AssertionResult] = Field(default_factory=list)
    findings: list[Finding] = Field(default_factory=list)
    summary: str = ""
    hash_chain_valid: bool = True


class TestRun(BaseModel):
    """Persisted test run metadata and summary."""

    run_id: str = Field(default_factory=new_uuid)
    scenario_id: str
    scenario_version: int = 1
    agent_mode: Literal["demo", "gemini", "gcp_vertex"] = "demo"
    model_id: str = "deterministic-v1"
    started_at: str = Field(default_factory=utc_now_iso)
    ended_at: str | None = None
    status: Literal["RUNNING", "PASS", "FAIL", "ERROR", "INCONCLUSIVE"] = "RUNNING"
    score: float = 0.0
    seed: int = 42
    config_hash: str = ""
    chain_head: str = ""
    summary: str = ""
    is_seeded: bool = False


class BlackboardRef(BaseModel):
    """Reference to a local or MCP Blackboard investigation."""

    blackboard_id: str
    backend_type: Literal["local", "mcp"]
    status: Literal["connected", "local_fallback", "error", "disabled"] = "local_fallback"
    metadata: dict[str, Any] = Field(default_factory=dict)


class BlackboardLink(BaseModel):
    """Link between a TestRun and a Blackboard investigation."""

    run_id: str
    backend_type: Literal["local", "mcp"]
    blackboard_id: str
    status: str
    last_synced_at: str = Field(default_factory=utc_now_iso)


class RegisteredAgent(BaseModel):
    """Imported remote agent metadata (strictly no credentials or secrets)."""

    agent_id: str = Field(default_factory=new_uuid)
    display_name: str
    provider: Literal["gcp_vertex"] = "gcp_vertex"
    project_id: str
    location: str = "us-central1"
    reasoning_engine_id: str
    description: str = ""
    environment: Literal["staging", "non_prod"] = "staging"
    created_at: str = Field(default_factory=utc_now_iso)
