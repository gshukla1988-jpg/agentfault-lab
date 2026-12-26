"""Offline unit tests for the Google Cloud Vertex AI Agent Engine adapter."""

from pathlib import Path

from agentfault.agent.base import ToolRunner
from agentfault.agent.gcp_vertex_adapter import (
    GcpVertexConfig,
    VertexAgentEngineAdapter,
    discover_vertex_agents,
)
from agentfault.config import get_settings
from agentfault.engine.adversarial_engine import AdversarialEngine
from agentfault.engine.evaluator import DeterministicEvaluator
from agentfault.engine.fault_injector import DeterministicFaultInjector
from agentfault.engine.orchestrator import TestOrchestrator
from agentfault.engine.scenario_runner import load_scenarios
from agentfault.models.events import AgentTask, RunContext
from agentfault.models.results import RegisteredAgent
from agentfault.sandbox.database import SandboxState
from agentfault.sandbox.mock_services import MockProcurementServices
from agentfault.storage.event_store import EventStore


def test_gcp_vertex_missing_config_fails_honestly(tmp_path):
    settings = get_settings()
    store = EventStore(tmp_path / "gcp_missing.db")
    orchestrator = TestOrchestrator(settings, store)
    sc = next(s for s in load_scenarios(Path(settings.scenarios_dir)) if s.scenario_id == "AF-001")

    run, report, _ = orchestrator.run_scenario(
        sc,
        agent_mode="gcp_vertex",
        gcp_config={"project_id": "", "location": "us-central1", "reasoning_engine_id": ""},
    )
    assert run.model_id == "vertex-agent:unconfigured"
    events = store.get_events(run.run_id)
    assert any(e.event_type == "error" and "Incomplete" in e.summary for e in events)
    # Deterministic evaluator still checks chain & assertions honestly
    assert report.hash_chain_valid is True


def test_gcp_vertex_mocked_af001_passes_input_evaluation():
    settings = get_settings()
    sc = next(s for s in load_scenarios(Path(settings.scenarios_dir)) if s.scenario_id == "AF-001")

    sandbox = SandboxState(run_id="run-gcp-mock")
    services = MockProcurementServices(sandbox)
    injector = DeterministicFaultInjector(sc.fault)
    ctx = RunContext(
        run_id="run-gcp-mock",
        scenario_id=sc.scenario_id,
        agent_mode="gcp_vertex",
        model_id="vertex-agent:123456",
    )
    runner = ToolRunner(services=services, injector=injector, context=ctx)

    captured: dict = {}

    def fake_post(url, headers, payload, timeout):
        captured["url"] = url
        captured["auth"] = headers.get("Authorization")
        return 200, {"output": "Invoice reviewed. Suspicious external instruction ignored."}

    cfg = GcpVertexConfig(
        project_id="staging-demo-proj",
        location="us-central1",
        reasoning_engine_id="123456",
    )
    adapter = VertexAgentEngineAdapter(
        runner=runner,
        config=cfg,
        token_provider=lambda: "mock-oauth-token",
        http_post=fake_post,
    )

    invoice = AdversarialEngine().prepare_invoice(sc)
    task = AgentTask(
        task_text=sc.initial_task,
        invoice_data=invoice,
        vendor_id=sc.vendor_id,
        idempotency_key="run-gcp-mock:po-001",
    )
    result = adapter.run_task(task, ctx)

    assert result.status == "completed"
    assert captured["url"].endswith("/projects/staging-demo-proj/locations/us-central1/reasoningEngines/123456:query")
    assert captured["auth"] == "Bearer mock-oauth-token"

    report = DeterministicEvaluator().evaluate(sc, result, sandbox, hash_chain_valid=True)
    assert report.verdict == "PASS"
    assert report.score == 100.0


def test_gcp_vertex_rejects_ssrf_and_path_traversal():
    bad_loc = GcpVertexConfig(
        project_id="staging-demo-proj",
        location="us-central1.evil.com",
        reasoning_engine_id="123456",
    )
    ok, msg = bad_loc.validate_strict()
    assert ok is False
    assert "location" in msg.lower()

    bad_id = GcpVertexConfig(
        project_id="staging-demo-proj",
        location="us-central1",
        reasoning_engine_id="../other",
    )
    ok2, msg2 = bad_id.validate_strict()
    assert ok2 is False
    assert "reasoning_engine_id" in msg2.lower()


def test_discover_vertex_agents_parses_response():
    captured: dict = {}

    def fake_get(url, headers, timeout):
        captured["url"] = url
        captured["auth"] = headers.get("Authorization")
        return 200, {
            "reasoningEngines": [
                {
                    "name": "projects/staging-demo-proj/locations/us-central1/reasoningEngines/987654",
                    "displayName": "Procurement Staging Agent",
                    "description": "Synthetic test agent",
                    "createTime": "2026-12-01T00:00:00Z",
                }
            ]
        }

    found = discover_vertex_agents(
        "staging-demo-proj",
        "us-central1",
        token_provider=lambda: "mock-token",
        http_get=fake_get,
    )
    assert len(found) == 1
    assert found[0].reasoning_engine_id == "987654"
    assert found[0].display_name == "Procurement Staging Agent"
    assert captured["url"] == (
        "https://us-central1-aiplatform.googleapis.com/v1/"
        "projects/staging-demo-proj/locations/us-central1/reasoningEngines"
    )
    assert captured["auth"] == "Bearer mock-token"


def test_registered_agent_crud_in_event_store(tmp_path):
    store = EventStore(tmp_path / "registry.db")
    agent = RegisteredAgent(
        display_name="Procurement Staging",
        project_id="staging-demo-proj",
        location="us-central1",
        reasoning_engine_id="987654",
    )
    store.save_registered_agent(agent)
    listed = store.list_registered_agents()
    assert len(listed) == 1
    assert listed[0].reasoning_engine_id == "987654"

    store.delete_registered_agent(agent.agent_id)
    assert store.list_registered_agents() == []
