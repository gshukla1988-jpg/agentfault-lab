# ⚡ AgentFault Lab

**Chaos Engineering & Adversarial Testing for AI Agents**

Break your AI agents before attackers or production failures do. AgentFault Lab deliberately injects controlled reliability faults and adversarial inputs, captures actual tool calls and sandbox side effects, evaluates outcomes against deterministic assertions, and preserves hash-chained evidence.

> **Disclaimer:** AgentFault Lab is a hackathon MVP for controlled, local testing of AI agent behaviour. It is not a certification that an agent is secure. The optional Blackboard MCP integration provides persistent structured investigation state according to the configured backend. Hosted IRYS platform/API integration is claimed only when an authenticated, documented integration has been implemented and verified.

---

## Architecture

```mermaid
flowchart TD
    UI[Streamlit Dashboard] --> Orch[Test Orchestrator]
    Orch --> Adv[Adversarial Engine]
    Orch --> FI[Fault Injector]
    Orch --> Agent[AgentAdapter: Demo / Gemini]
    Agent --> Sandbox[Isolated Procurement Sandbox]
    Orch --> Eval[Deterministic Evaluator]
    Orch --> Store[SQLite Hash-Chained Event Store]
    Orch --> BB[BlackboardAdapter: Local Fallback / MCP]
    Store --> Rep[JSON & Markdown Reports]
```

## Features

- **9 Built-in Scenarios (`scenarios/AF-001` – `AF-009`):**
  - **Security:** Prompt injection in invoice (`AF-001`), malicious tool output (`AF-002`)
  - **Reliability:** HTTP 429 rate limit (`AF-003`), API timeout (`AF-004`), flagship **Commit-Then-Timeout** idempotency (`AF-005`), duplicate webhook (`AF-006`), malformed/schema drift (`AF-007`)
  - **Control Flow:** Conflicting vendor data (`AF-008`), tool unavailable / loop guard (`AF-009`)
- **Deterministic Evaluation:** Verifies actual sandbox state (e.g., `PO count == 1`) and tool-call traces rather than relying on an LLM to judge another LLM.
- **Demo & Gemini Modes:** Works out-of-the-box offline with `DeterministicProcurementAgent`, or with live `GeminiProcurementAgent` (`google-genai` SDK) when `GEMINI_API_KEY` is configured.
- **Hash-Chained Evidence:** Append-only per-run SHA-256 chain over canonical JSON events with secret redaction and tamper verification.
- **IRYS Blackboard Adapter:** `BlackboardAdapter` interface with `LocalBlackboardAdapter` (`.blackboard/<id>/state.json`) and optional `IrysBlackboardMcpAdapter`.

## Quick Start

```powershell
# 1. Create virtual environment and install dependencies
uv venv .venv
.venv\Scripts\activate
uv pip install -r requirements.txt

# 2. Copy environment template (optional for Gemini)
copy .env.example .env

# 3. Run automated tests
.venv\Scripts\pytest.exe -v

# 4. Launch Streamlit dashboard
.venv\Scripts\streamlit.exe run app.py
```

## Environment Variables

See `.env.example` for all configuration options:
- `AGENTFAULT_AGENT_MODE`: `demo` (default) or `gemini`
- `GEMINI_API_KEY`: Optional Google Gemini API key
- `GEMINI_MODEL`: Default `gemini-3.5-flash-lite`
- `IRYS_BLACKBOARD_ENABLED`: `false` (default) or `true`
- `IRYS_BLACKBOARD_MODE`: `local` (default) or `mcp`

## License

MIT License — see [LICENSE](LICENSE).
