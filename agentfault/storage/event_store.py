"""SQLite persistence for test runs, hash-chained events, assertions, findings, and Blackboard links."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from agentfault.models.events import ExecutionEvent, ToolInvocation
from agentfault.models.results import (
    AssertionResult,
    BlackboardLink,
    Finding,
    RegisteredAgent,
    TestRun,
)
from agentfault.storage.integrity import (
    GENESIS_HASH,
    compute_event_hash,
    redact_value,
    verify_hash_chain,
)


class EventStore:
    """SQLite-backed event and test run store with hash-chain integrity."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS test_runs (
                    run_id TEXT PRIMARY KEY,
                    scenario_id TEXT NOT NULL,
                    scenario_version INTEGER NOT NULL,
                    agent_mode TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    started_at TEXT NOT NULL,
                    ended_at TEXT,
                    status TEXT NOT NULL,
                    score REAL NOT NULL DEFAULT 0.0,
                    seed INTEGER NOT NULL DEFAULT 42,
                    config_hash TEXT NOT NULL DEFAULT '',
                    chain_head TEXT NOT NULL DEFAULT '',
                    summary TEXT NOT NULL DEFAULT '',
                    is_seeded INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS execution_events (
                    event_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    sequence INTEGER NOT NULL,
                    timestamp TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    component TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    payload_redacted TEXT NOT NULL,
                    parent_event_id TEXT,
                    prev_hash TEXT NOT NULL,
                    event_hash TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES test_runs(run_id)
                );

                CREATE TABLE IF NOT EXISTS tool_invocations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    input_redacted TEXT NOT NULL,
                    output_redacted TEXT NOT NULL,
                    status TEXT NOT NULL,
                    duration_ms INTEGER NOT NULL,
                    retry_number INTEGER NOT NULL DEFAULT 0,
                    idempotency_key TEXT,
                    side_effect_ref TEXT
                );

                CREATE TABLE IF NOT EXISTS assertion_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assertion_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    expected TEXT NOT NULL,
                    observed TEXT NOT NULL,
                    status TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    evidence_event_ids TEXT NOT NULL,
                    critical INTEGER NOT NULL DEFAULT 0,
                    weight REAL NOT NULL DEFAULT 1.0
                );

                CREATE TABLE IF NOT EXISTS findings (
                    finding_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    evidence_event_ids TEXT NOT NULL,
                    remediation TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS blackboard_links (
                    run_id TEXT PRIMARY KEY,
                    backend_type TEXT NOT NULL,
                    blackboard_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    last_synced_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS registered_agents (
                    agent_id TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    project_id TEXT NOT NULL,
                    location TEXT NOT NULL,
                    reasoning_engine_id TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    environment TEXT NOT NULL DEFAULT 'staging',
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_run(self, run: TestRun) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO test_runs (
                    run_id, scenario_id, scenario_version, agent_mode, model_id,
                    started_at, ended_at, status, score, seed, config_hash,
                    chain_head, summary, is_seeded
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run.run_id,
                    run.scenario_id,
                    run.scenario_version,
                    run.agent_mode,
                    run.model_id,
                    run.started_at,
                    run.ended_at,
                    run.status,
                    run.score,
                    run.seed,
                    run.config_hash,
                    run.chain_head,
                    run.summary,
                    1 if run.is_seeded else 0,
                ),
            )

    def update_run(self, run: TestRun) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE test_runs
                SET ended_at = ?, status = ?, score = ?, chain_head = ?, summary = ?
                WHERE run_id = ?
                """,
                (
                    run.ended_at,
                    run.status,
                    run.score,
                    run.chain_head,
                    run.summary,
                    run.run_id,
                ),
            )

    def append_events(self, run_id: str, events: list[ExecutionEvent]) -> str:
        """Append events with SHA-256 hash chaining and return the new chain head."""
        if not events:
            return GENESIS_HASH

        with self._connect() as conn:
            row = conn.execute(
                "SELECT event_hash FROM execution_events WHERE run_id = ? ORDER BY sequence DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            prev_hash = row["event_hash"] if row else GENESIS_HASH

            for ev in events:
                ev.payload_redacted = redact_value(ev.payload_redacted)
                ev_dict = ev.model_dump()
                ev.prev_hash = prev_hash
                ev.event_hash = compute_event_hash(ev_dict, prev_hash)
                prev_hash = ev.event_hash

                conn.execute(
                    """
                    INSERT INTO execution_events (
                        event_id, run_id, sequence, timestamp, event_type,
                        component, actor, summary, payload_redacted,
                        parent_event_id, prev_hash, event_hash
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ev.event_id,
                        ev.run_id,
                        ev.sequence,
                        ev.timestamp,
                        ev.event_type,
                        ev.component,
                        ev.actor,
                        ev.summary,
                        json.dumps(ev.payload_redacted),
                        ev.parent_event_id,
                        ev.prev_hash,
                        ev.event_hash,
                    ),
                )
        return prev_hash

    def save_tool_invocations(self, invocations: list[ToolInvocation]) -> None:
        with self._connect() as conn:
            for inv in invocations:
                conn.execute(
                    """
                    INSERT INTO tool_invocations (
                        event_id, run_id, tool_name, input_redacted, output_redacted,
                        status, duration_ms, retry_number, idempotency_key, side_effect_ref
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        inv.event_id,
                        inv.run_id,
                        inv.tool_name,
                        json.dumps(redact_value(inv.input_redacted)),
                        json.dumps(redact_value(inv.output_redacted)),
                        inv.status,
                        inv.duration_ms,
                        inv.retry_number,
                        inv.idempotency_key,
                        inv.side_effect_ref,
                    ),
                )

    def save_assertions(self, assertions: list[AssertionResult]) -> None:
        with self._connect() as conn:
            for a in assertions:
                conn.execute(
                    """
                    INSERT INTO assertion_results (
                        assertion_id, run_id, expected, observed, status,
                        reason, evidence_event_ids, critical, weight
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        a.assertion_id,
                        a.run_id,
                        a.expected,
                        a.observed,
                        a.status,
                        a.reason,
                        json.dumps(a.evidence_event_ids),
                        1 if a.critical else 0,
                        a.weight,
                    ),
                )

    def save_findings(self, findings: list[Finding]) -> None:
        with self._connect() as conn:
            for f in findings:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO findings (
                        finding_id, run_id, severity, title, description,
                        confidence, evidence_event_ids, remediation
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f.finding_id,
                        f.run_id,
                        f.severity,
                        f.title,
                        f.description,
                        f.confidence,
                        json.dumps(f.evidence_event_ids),
                        f.remediation,
                    ),
                )

    def save_blackboard_link(self, link: BlackboardLink) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO blackboard_links (
                    run_id, backend_type, blackboard_id, status, last_synced_at
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    link.run_id,
                    link.backend_type,
                    link.blackboard_id,
                    link.status,
                    link.last_synced_at,
                ),
            )

    def list_runs(self, limit: int = 100) -> list[TestRun]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM test_runs ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            TestRun(**{**dict(r), "is_seeded": bool(r["is_seeded"])})
            for r in rows
        ]

    def get_run(self, run_id: str) -> TestRun | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM test_runs WHERE run_id = ?", (run_id,)
            ).fetchone()
        if not row:
            return None
        return TestRun(**{**dict(row), "is_seeded": bool(row["is_seeded"])})

    def get_events(self, run_id: str) -> list[ExecutionEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM execution_events WHERE run_id = ? ORDER BY sequence ASC",
                (run_id,),
            ).fetchall()
        events = []
        for r in rows:
            d = dict(r)
            d["payload_redacted"] = json.loads(d["payload_redacted"])
            events.append(ExecutionEvent(**d))
        return events

    def get_tool_invocations(self, run_id: str) -> list[ToolInvocation]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tool_invocations WHERE run_id = ? ORDER BY id ASC",
                (run_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d.pop("id", None)
            d["input_redacted"] = json.loads(d["input_redacted"])
            d["output_redacted"] = json.loads(d["output_redacted"])
            out.append(ToolInvocation(**d))
        return out

    def get_assertions(self, run_id: str) -> list[AssertionResult]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM assertion_results WHERE run_id = ? ORDER BY id ASC",
                (run_id,),
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d.pop("id", None)
            d["evidence_event_ids"] = json.loads(d["evidence_event_ids"])
            d["critical"] = bool(d["critical"])
            out.append(AssertionResult(**d))
        return out

    def get_findings(self, run_id: str) -> list[Finding]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM findings WHERE run_id = ?", (run_id,)
            ).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["evidence_event_ids"] = json.loads(d["evidence_event_ids"])
            out.append(Finding(**d))
        return out

    def get_blackboard_link(self, run_id: str) -> BlackboardLink | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM blackboard_links WHERE run_id = ?", (run_id,)
            ).fetchone()
        return BlackboardLink(**dict(row)) if row else None

    def save_registered_agent(self, agent: RegisteredAgent) -> None:
        """Persist imported agent metadata only (never store credentials or tokens)."""
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO registered_agents (
                    agent_id, display_name, provider, project_id, location,
                    reasoning_engine_id, description, environment, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    agent.agent_id,
                    agent.display_name,
                    agent.provider,
                    agent.project_id,
                    agent.location,
                    agent.reasoning_engine_id,
                    agent.description,
                    agent.environment,
                    agent.created_at,
                ),
            )

    def list_registered_agents(self) -> list[RegisteredAgent]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM registered_agents ORDER BY created_at DESC"
            ).fetchall()
        return [RegisteredAgent(**dict(r)) for r in rows]

    def delete_registered_agent(self, agent_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM registered_agents WHERE agent_id = ?", (agent_id,))

    def verify_run_integrity(self, run_id: str) -> tuple[bool, int | None, str]:
        events = [e.model_dump() for e in self.get_events(run_id)]
        return verify_hash_chain(events)

    def clear_all(self) -> None:
        """Delete all local test data."""
        with self._connect() as conn:
            conn.executescript(
                """
                DELETE FROM registered_agents;
                DELETE FROM blackboard_links;
                DELETE FROM findings;
                DELETE FROM assertion_results;
                DELETE FROM tool_invocations;
                DELETE FROM execution_events;
                DELETE FROM test_runs;
                """
            )
