"""Non-production adapter for importing and testing Google Cloud Vertex AI Agent Engine agents."""

from __future__ import annotations

import json
from typing import Any, Callable

from pydantic import BaseModel

from agentfault.agent.base import ToolRunner
from agentfault.models.events import AgentRunResult, AgentTask, RunContext

CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


class GcpVertexConfig(BaseModel):
    """Connection config for a staging Vertex AI Agent Engine deployment."""

    project_id: str = ""
    location: str = "us-central1"
    reasoning_engine_id: str = ""

    @property
    def is_complete(self) -> bool:
        return bool(
            self.project_id.strip()
            and self.location.strip()
            and self.reasoning_engine_id.strip()
        )

    @property
    def query_url(self) -> str:
        return (
            f"https://{self.location.strip()}-aiplatform.googleapis.com/v1/"
            f"projects/{self.project_id.strip()}/locations/{self.location.strip()}/"
            f"reasoningEngines/{self.reasoning_engine_id.strip()}:query"
        )


def _default_token_provider() -> str:
    """Obtain an OAuth2 bearer token using Application Default Credentials."""
    import google.auth
    from google.auth.transport.requests import Request

    credentials, _ = google.auth.default(scopes=[CLOUD_PLATFORM_SCOPE])
    credentials.refresh(Request())
    if not credentials.token:
        raise RuntimeError("ADC returned an empty access token.")
    return str(credentials.token)


def _default_http_post(
    url: str, headers: dict[str, str], payload: dict[str, Any], timeout: int = 30
) -> tuple[int, dict[str, Any]]:
    import requests

    resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
    try:
        data = resp.json()
    except ValueError:
        data = {"raw_text": resp.text[:1000]}
    return resp.status_code, data


class VertexAgentEngineAdapter:
    """Calls a staging Vertex AI Agent Engine (:query) endpoint for input-side testing.

    Note: Because remote tools live inside GCP, tool-level fault injection requires
    a staging Fault Proxy / MCP Server (Phase 2 roadmap). This adapter supports
    input-side adversarial testing (e.g., prompt injection, conflict/leakage probes).
    """

    def __init__(
        self,
        runner: ToolRunner,
        config: GcpVertexConfig,
        token_provider: Callable[[], str] | None = None,
        http_post: Callable[[str, dict[str, str], dict[str, Any], int], tuple[int, dict[str, Any]]] | None = None,
    ) -> None:
        self.runner = runner
        self.config = config
        self._token_provider = token_provider or _default_token_provider
        self._http_post = http_post or _default_http_post

    def run_task(self, task: AgentTask, context: RunContext) -> AgentRunResult:
        if not self.config.is_complete:
            msg = (
                "Incomplete Vertex AI Agent Engine configuration: "
                "project_id, location, and reasoning_engine_id are required."
            )
            self.runner.add_event("error", "gcp_vertex_adapter", context.model_id, msg)
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response=msg,
                error_message=msg,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
            )

        try:
            token = self._token_provider()
        except Exception as exc:
            msg = f"Google Cloud credentials unavailable (ADC): {exc}"
            self.runner.add_event("error", "gcp_vertex_adapter", context.model_id, msg)
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response=msg,
                error_message=msg,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
            )

        prompt = (
            f"Task: {task.task_text}\n"
            f"Vendor ID: {task.vendor_id}\n"
            f"Idempotency Key: {task.idempotency_key}\n"
            f"Invoice Data: {json.dumps(task.invoice_data)}"
        )
        payload = {"input": {"message": prompt}}
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }

        self.runner.add_event(
            "agent_step",
            "gcp_vertex_adapter",
            context.model_id,
            f"Querying Vertex AI Agent Engine {self.config.reasoning_engine_id} in {self.config.location}.",
            {
                "project_id": self.config.project_id,
                "location": self.config.location,
                "reasoning_engine_id": self.config.reasoning_engine_id,
            },
        )

        try:
            status_code, body = self._http_post(self.config.query_url, headers, payload, 30)
        except Exception as exc:
            msg = f"Vertex AI Agent Engine request failed: {exc}"
            self.runner.add_event("error", "gcp_vertex_adapter", context.model_id, msg)
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response=msg,
                turns_used=1,
                error_message=msg,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
            )

        if status_code >= 400:
            msg = f"Vertex AI Agent Engine returned HTTP {status_code}."
            self.runner.add_event(
                "error",
                "gcp_vertex_adapter",
                context.model_id,
                msg,
                {"status_code": status_code, "response": body},
            )
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response=msg,
                turns_used=1,
                error_message=msg,
                events=self.runner.events,
                tool_invocations=self.runner.invocations,
            )

        output = body.get("output", body)
        final_text = output if isinstance(output, str) else json.dumps(output)

        self.runner.add_event(
            "agent_step",
            "gcp_vertex_adapter",
            context.model_id,
            "Received response from Vertex AI Agent Engine.",
            {"status_code": status_code, "response_preview": final_text[:300]},
        )

        return AgentRunResult(
            run_id=context.run_id,
            status="completed",
            final_response=final_text,
            turns_used=1,
            tool_calls_used=len(self.runner.invocations),
            events=self.runner.events,
            tool_invocations=self.runner.invocations,
        )
