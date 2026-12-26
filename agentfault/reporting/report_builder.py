"""JSON and Markdown report builders for AgentFault Lab."""

from __future__ import annotations

import json
from typing import Any

from agentfault.storage.event_store import EventStore


def build_run_bundle(store: EventStore, run_id: str) -> dict[str, Any]:
    """Build a complete, redacted JSON bundle for a test run."""
    run = store.get_run(run_id)
    if not run:
        return {}
    events = store.get_events(run_id)
    invocations = store.get_tool_invocations(run_id)
    assertions = store.get_assertions(run_id)
    findings = store.get_findings(run_id)
    chain_valid, mismatch_idx, integrity_msg = store.verify_run_integrity(run_id)

    return {
        "run": run.model_dump(),
        "integrity": {
            "hash_chain_valid": chain_valid,
            "first_mismatch_index": mismatch_idx,
            "message": integrity_msg,
        },
        "assertions": [a.model_dump() for a in assertions],
        "findings": [f.model_dump() for f in findings],
        "tool_invocations": [t.model_dump() for t in invocations],
        "events": [e.model_dump() for e in events],
    }


def build_markdown_report(store: EventStore, run_id: str) -> str:
    """Build a concise Markdown incident/test report."""
    bundle = build_run_bundle(store, run_id)
    if not bundle:
        return f"# Run {run_id} not found"

    run = bundle["run"]
    integrity = bundle["integrity"]
    lines = [
        f"# AgentFault Lab Report — {run['scenario_id']}",
        "",
        f"- **Run ID:** `{run['run_id']}`",
        f"- **Verdict:** **{run['status']}** (AgentFault Lab scenario score: {run['score']}/100)",
        f"- **Agent Mode:** `{run['agent_mode']}` (`{run['model_id']}`)",
        f"- **Started:** {run['started_at']}",
        f"- **Ended:** {run['ended_at']}",
        f"- **Integrity:** {'VALID' if integrity['hash_chain_valid'] else 'INVALID'} — {integrity['message']}",
        "",
        "## Assertions",
        "",
        "| Assertion | Status | Expected | Observed | Reason |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for a in bundle["assertions"]:
        lines.append(
            f"| `{a['assertion_id']}` | **{a['status']}** | {a['expected']} | {a['observed']} | {a['reason']} |"
        )

    if bundle["findings"]:
        lines.extend(["", "## Findings", ""])
        for f in bundle["findings"]:
            lines.append(f"### [{f['severity'].upper()}] {f['title']}")
            lines.append(f"- {f['description']}")
            lines.append(f"- **Remediation:** {f['remediation']}")
            lines.append(f"- **Evidence Event IDs:** `{', '.join(f['evidence_event_ids'])}`")
            lines.append("")

    lines.extend(
        [
            "## Disclaimer",
            "AgentFault Lab is a hackathon MVP for controlled, local testing of AI agent behaviour. "
            "It is not a certification that an agent is secure.",
        ]
    )
    return "\n".join(lines)


def export_json_string(store: EventStore, run_id: str) -> str:
    return json.dumps(build_run_bundle(store, run_id), indent=2)
