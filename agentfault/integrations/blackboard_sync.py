"""Helper to persist complete run evidence manifests to a BlackboardAdapter."""

from __future__ import annotations

from agentfault.integrations.blackboard_base import BlackboardAdapter
from agentfault.models.results import BlackboardLink, BlackboardRef, EvaluationReport, TestRun
from agentfault.models.scenario import Scenario
from agentfault.storage.event_store import EventStore


def persist_run_to_blackboard(
    bb_adapter: BlackboardAdapter,
    store: EventStore,
    scenario: Scenario,
    run: TestRun,
    report: EvaluationReport,
) -> BlackboardRef:
    """Create a Blackboard investigation populated with run manifest, findings, and signals."""
    ref = bb_adapter.create_investigation(
        {
            "scenario_id": scenario.scenario_id,
            "scenario_name": scenario.name,
            "run_id": run.run_id,
            "agent_mode": run.agent_mode,
            "model_id": run.model_id,
            "verdict": report.verdict,
            "score": report.score,
            "chain_head": run.chain_head,
        }
    )

    bb_adapter.add_document(
        ref,
        "Run Evidence Manifest",
        {
            "run_id": run.run_id,
            "scenario_id": scenario.scenario_id,
            "scenario_name": scenario.name,
            "agent_mode": run.agent_mode,
            "model_id": run.model_id,
            "verdict": report.verdict,
            "score": report.score,
            "hash_chain_valid": report.hash_chain_valid,
            "chain_head": run.chain_head,
            "summary": report.summary,
            "assertions": [a.model_dump() for a in report.assertions],
        },
    )

    for finding in report.findings:
        bb_adapter.record_finding(ref, finding)

    if report.verdict != "PASS" or not report.hash_chain_valid:
        bb_adapter.add_signal(
            ref,
            "unresolved_failure",
            report.summary or f"Run {run.run_id} ended with verdict {report.verdict}.",
            run.run_id,
        )

    store.save_blackboard_link(
        BlackboardLink(
            run_id=run.run_id,
            backend_type=ref.backend_type,
            blackboard_id=ref.blackboard_id,
            status=ref.status,
        )
    )
    return ref
