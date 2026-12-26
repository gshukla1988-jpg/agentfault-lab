"""Non-production, security-hardened adapter for Google Cloud Vertex AI Agent Engine."""

from __future__ import annotations

import json
import re
from typing import Any, Callable
from urllib.parse import urlparse

from pydantic import BaseModel

from agentfault.agent.base import ToolRunner
from agentfault.models.events import AgentRunResult, AgentTask, RunContext

CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"

_PROJECT_ID_RE = re.compile(r"^[a-z][a-z0-9-]{4,28}[a-z0-9]$")
_LOCATION_RE = re.compile(r"^[a-z]+-[a-z]+[0-9]$")
_ENGINE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_VERTEX_HOST_RE = re.compile(r"^[a-z]+-[a-z]+[0-9]-aiplatform\.googleapis\.com$")


def _assert_safe_vertex_url(url: str) -> None:
    """Block non-HTTPS schemes and unexpected hosts to prevent SSRF / token leakage."""
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"Refusing non-HTTPS URL scheme: {parsed.scheme!r}")
    if not parsed.hostname or not _VERTEX_HOST_RE.fullmatch(parsed.hostname):
        raise ValueError(f"Refusing untrusted Vertex AI host: {parsed.hostname!r}")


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

    def validate_strict(self) -> tuple[bool, str]:
        """Validate GCP identifiers strictly to prevent SSRF or URL path injection."""
        proj = self.project_id.strip()
        loc = self.location.strip()
        eng = self.reasoning_engine_id.strip()
        if not (proj and loc and eng):
            return (
                False,
                "Incomplete Vertex AI Agent Engine configuration: "
                "project_id, location, and reasoning_engine_id are required.",
            )
        if not _PROJECT_ID_RE.fullmatch(proj):
            return False, f"Invalid GCP project_id format: {proj!r}."
        if not _LOCATION_RE.fullmatch(loc):
            return False, f"Invalid GCP location format: {loc!r}."
        if not _ENGINE_ID_RE.fullmatch(eng):
            return False, f"Invalid reasoning_engine_id format: {eng!r}."
        return True, ""

    @property
    def query_url(self) -> str:
        url = (
            f"https://{self.location.strip()}-aiplatform.googleapis.com/v1/"
            f"projects/{self.project_id.strip()}/locations/{self.location.strip()}/"
            f"reasoningEngines/{self.reasoning_engine_id.strip()}:query"
        )
        _assert_safe_vertex_url(url)
        return url


class DiscoveredGcpAgent(BaseModel):
    """Metadata discovered from Vertex AI Reasoning Engines list API (zero credentials)."""

    reasoning_engine_id: str
    display_name: str
    description: str = ""
    project_id: str
    location: str
    create_time: str = ""


def _default_token_provider() -> str:
    """Obtain a short-lived OAuth2 bearer token via Application Default Credentials."""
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

    _assert_safe_vertex_url(url)
    resp = requests.post(
        url,
        headers=headers,
        json=payload,
        timeout=timeout,
        verify=True,
        allow_redirects=False,
    )
    try:
        data = resp.json()
    except ValueError:
        data = {"raw_text": resp.text[:1000]}
    return resp.status_code, data


def _default_http_get(
    url: str, headers: dict[str, str], timeout: int = 20
) -> tuple[int, dict[str, Any]]:
    import requests

    _assert_safe_vertex_url(url)
    resp = requests.get(
        url,
        headers=headers,
        timeout=timeout,
        verify=True,
        allow_redirects=False,
    )
    try:
        data = resp.json()
    except ValueError:
        data = {"raw_text": resp.text[:1000]}
    return resp.status_code, data


def discover_vertex_agents(
    project_id: str,
    location: str = "us-central1",
    token_provider: Callable[[], str] | None = None,
    http_get: Callable[[str, dict[str, str], int], tuple[int, dict[str, Any]]] | None = None,
) -> list[DiscoveredGcpAgent]:
    """Discover deployed Vertex AI Agent Engine instances using short-lived ADC tokens."""
    proj = project_id.strip()
    loc = location.strip()
    if not _PROJECT_ID_RE.fullmatch(proj):
        raise ValueError(f"Invalid GCP project_id format: {proj!r}.")
    if not _LOCATION_RE.fullmatch(loc):
        raise ValueError(f"Invalid GCP location format: {loc!r}.")

    url = f"https://{loc}-aiplatform.googleapis.com/v1/projects/{proj}/locations/{loc}/reasoningEngines"
    _assert_safe_vertex_url(url)

    get_token = token_provider or _default_token_provider
    do_get = http_get or _default_http_get
    token = get_token()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    status_code, body = do_get(url, headers, 20)
    if status_code >= 400:
        raise RuntimeError(f"Vertex AI discovery returned HTTP {status_code}.")

    discovered: list[DiscoveredGcpAgent] = []
    for item in body.get("reasoningEngines", []) or []:
        full_name = str(item.get("name", ""))
        eng_id = full_name.rsplit("/", 1)[-1] if full_name else ""
        if not eng_id or not _ENGINE_ID_RE.fullmatch(eng_id):
            continue
        discovered.append(
            DiscoveredGcpAgent(
                reasoning_engine_id=eng_id,
                display_name=str(item.get("displayName") or eng_id),
                description=str(item.get("description") or ""),
                project_id=proj,
                location=loc,
                create_time=str(item.get("createTime") or ""),
            )
        )
    return discovered


class VertexAgentEngineAdapter:
    """Calls a staging Vertex AI Agent Engine (:query) endpoint for input-side testing.

    Security controls:
    - Strict regex validation for project_id, location, and reasoning_engine_id.
    - HTTPS-only requests restricted to `*-aiplatform.googleapis.com`.
    - TLS certificate verification (`verify=True`) and `allow_redirects=False`.
    - Short-lived OAuth2 tokens via ADC; zero credentials stored or logged.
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
        ok, err_msg = self.config.validate_strict()
        if not ok:
            self.runner.add_event("error", "gcp_vertex_adapter", context.model_id, err_msg)
            return AgentRunResult(
                run_id=context.run_id,
                status="failed",
                final_response=err_msg,
                error_message=err_msg,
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
