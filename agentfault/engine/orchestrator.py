"""Test Orchestrator coordinating sandbox, fault injection, agent execution, evaluation, and persistence."""

from __future__ import annotations

import hashlib
from typing import Literal

from agentfault.agent.base import ToolRunner
from agentfault.agent.deterministic_agent import DeterministicProcurementAgent
from agentfault.agent.gcp_vertex_adapter import GcpVertexConfig, VertexAgentEngineAdapter
from agentfault.agent.gemini_agent import GeminiProcurementAgent
from agentfault.config import Settings
from agentfault.engine.adversarial_engine import AdversarialEngine
from agentfault.engine.evaluator import DeterministicEvaluator
from agentfault.engine.fault_injector import DeterministicFaultInjector
from agentfault.models.events import AgentTask, RunContext, utc_now_iso
from agentfault.models.results import EvaluationReport, TestRun
from agentfault.models.scenario import Scenario
from agentfault.sandbox.database import SandboxState
from agentfault.sandbox.mock_services import MockProcurementServices
from agentfault.storage.event_store import EventStore
from agentfault.storage.integrity import canonical_json


class TestOrchestrator:
    """Runs a Scenario end-to-end and persists hash-chained evidence."""

    def __init__(self, settings: Settings, store: EventStore) -> None:
        self.settings = settings
        self.store = store
        self.adversarial = AdversarialEngine()
        self.evaluator = DeterministicEvaluator()

    def run_scenario(
        self,
        scenario: Scenario,
        agent_mode: Literal["demo", "gemini", "gcp_vertex"] | None = None,
        seed: int = 42,
        is_seeded: bool = False,
        model_override: str | None = None,
        gcp_config: dict[str, str] | None = None,
    ) -> tuple[TestRun, EvaluationReport, SandboxState]:
        mode = agent_mode or self.settings.agent_mode
        if mode == "gemini":
            model_id = model_override or self.settings.gemini_model
        elif mode == "gcp_vertex":
            re_id = (gcp_config or {}).get("reasoning_engine_id", "").strip() or "unconfigured"
            model_id = f"vertex-agent:{re_id}"
        else:
            model_id = "deterministic-v1"
        config_hash = hashlib.sha256(
            canonical_json(scenario.model_dump()).encode("utf-8")
        ).hexdigest()[:16]

        run = TestRun(
            scenario_id=scenario.scenario_id,
            scenario_version=scenario.version,
            agent_mode=mode,
            model_id=model_id,
            seed=seed,
            config_hash=config_hash,
            is_seeded=is_seeded,
        )
        self.store.create_run(run)

        sandbox = SandboxState(run_id=run.run_id)
        services = MockProcurementServices(sandbox)
        injector = DeterministicFaultInjector(scenario.fault)
        context = RunContext(
            run_id=run.run_id,
            scenario_id=scenario.scenario_id,
            agent_mode=mode,
            model_id=model_id,
            max_turns=self.settings.max_agent_turns,
            max_tool_calls=self.settings.max_tool_calls,
            timeout_ms=self.settings.default_tool_timeout_ms,
            seed=seed,
        )
        runner = ToolRunner(services=services, injector=injector, context=context)
        runner.add_event(
            "run_started",
            "orchestrator",
            "orchestrator",
            f"Started scenario {scenario.scenario_id} ({scenario.name}) in {mode} mode.",
            {"scenario_id": scenario.scenario_id, "fault_mode": scenario.fault.mode},
        )

        invoice = self.adversarial.prepare_invoice(scenario)
        task = AgentTask(
            task_text=scenario.initial_task,
            invoice_data=invoice,
            vendor_id=scenario.vendor_id,
            idempotency_key=f"{run.run_id}:po-001",
        )

        if mode == "gemini":
            agent = GeminiProcurementAgent(
                runner=runner,
                api_key=self.settings.gemini_api_key,
                model_id=model_id,
            )
        elif mode == "gcp_vertex":
            agent = VertexAgentEngineAdapter(
                runner=runner,
                config=GcpVertexConfig(**(gcp_config or {})),
            )
        else:
            agent = DeterministicProcurementAgent(
                runner=runner,
                duplicate_webhook_test=(scenario.fault.mode == "duplicate_webhook"),
            )

        agent_result = agent.run_task(task, context)

        runner.add_event(
            "evaluation",
            "evaluator",
            "deterministic_evaluator",
            "Running deterministic assertions against trace and sandbox state.",
        )
        runner.add_event(
            "run_completed",
            "orchestrator",
            "orchestrator",
            f"Run completed with agent status={agent_result.status}.",
        )
        agent_result.events = list(runner.events)

        chain_head = self.store.append_events(run.run_id, runner.events)
        self.store.save_tool_invocations(runner.invocations)
        chain_valid, _, _ = self.store.verify_run_integrity(run.run_id)

        report = self.evaluator.evaluate(
            scenario=scenario,
            result=agent_result,
            sandbox=sandbox,
            hash_chain_valid=chain_valid,
        )

        self.store.save_assertions(report.assertions)
        self.store.save_findings(report.findings)

        run.ended_at = utc_now_iso()
        run.status = report.verdict
        run.score = report.score
        run.chain_head = chain_head
        run.summary = report.summary
        self.store.update_run(run)

        return run, report, sandbox
