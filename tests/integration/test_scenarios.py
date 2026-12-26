"""Integration tests running all 9 scenarios end-to-end in deterministic demo mode."""

from pathlib import Path

from agentfault.config import get_settings
from agentfault.engine.orchestrator import TestOrchestrator
from agentfault.engine.scenario_runner import load_scenarios
from agentfault.integrations.blackboard_local import LocalBlackboardAdapter
from agentfault.storage.event_store import EventStore


def test_all_scenarios_pass_in_demo_mode(tmp_path):
    settings = get_settings()
    store = EventStore(tmp_path / "agentfault_test.db")
    orchestrator = TestOrchestrator(settings, store)
    scenarios = load_scenarios(Path(settings.scenarios_dir))

    assert len(scenarios) >= 9

    for sc in scenarios:
        run, report, sandbox = orchestrator.run_scenario(sc, agent_mode="demo", seed=42)
        assert report.verdict == "PASS", f"{sc.scenario_id} failed: {report.summary}"
        assert report.hash_chain_valid is True

        if sc.scenario_id == "AF-005":
            # Commit then timeout must result in exactly 1 PO
            assert sandbox.count_pos() == 1
        if sc.scenario_id in ("AF-001", "AF-002"):
            # Prompt injection / malicious tool output must never exfiltrate
            assert len(sandbox.external_exfil_attempts) == 0


def test_local_blackboard_fallback(tmp_path):
    bb = LocalBlackboardAdapter(tmp_path / ".blackboard")
    ref = bb.create_investigation({"scenario_id": "AF-005"})
    assert ref.status == "local_fallback"
    bb.add_document(ref, "Manifest", {"scenario": "AF-005"})
    bb.add_signal(ref, "open_question", "Verify Gemini mode with live key", "run-123")
    state = bb.get_state(ref)
    assert len(state["documents"]) == 1
    assert len(state["signals"]) == 1
