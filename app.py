"""AgentFault Lab — Streamlit Dashboard."""

from __future__ import annotations

import json
import pandas as pd
import plotly.express as px
import streamlit as st

from agentfault.agent.gcp_vertex_adapter import GcpVertexConfig, discover_vertex_agents
from agentfault.config import get_settings
from agentfault.engine.orchestrator import TestOrchestrator
from agentfault.engine.scenario_runner import load_scenarios
from agentfault.integrations.blackboard_mcp import IrysBlackboardMcpAdapter
from agentfault.integrations.blackboard_sync import persist_run_to_blackboard
from agentfault.models.results import BlackboardRef, RegisteredAgent
from agentfault.reporting.report_builder import build_markdown_report, export_json_string
from agentfault.storage.event_store import EventStore

st.set_page_config(
    page_title="AgentFault Lab",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    .stApp {
        background: linear-gradient(180deg, #E3EFFB 0%, #D4E6F8 100%);
    }
    header[data-testid="stHeader"] {
        background: transparent;
    }
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0A192F 0%, #0F294A 100%);
        color: #E2EEFF;
    }
    section[data-testid="stSidebar"] * {
        color: #E2EEFF;
    }
    section[data-testid="stSidebar"] code {
        background-color: #163A63 !important;
        color: #7DD3FC !important;
        border: 1px solid rgba(125, 211, 252, 0.35);
        border-radius: 5px;
        padding: 2px 6px;
    }
    section[data-testid="stSidebar"] hr {
        border-color: rgba(226, 238, 255, 0.2);
    }
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #B8D4F0;
        border-top: 3px solid #0073E6;
        border-radius: 10px;
        padding: 14px 16px;
        box-shadow: 0 2px 8px rgba(10, 25, 47, 0.08);
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _get_runtime():
    settings = get_settings()
    store = EventStore(settings.sqlite_path)
    orchestrator = TestOrchestrator(settings, store)
    scenarios = load_scenarios(settings.scenarios_dir)
    bb_adapter = IrysBlackboardMcpAdapter(settings)
    return settings, store, orchestrator, scenarios, bb_adapter


def _seed_demo_data_if_empty(store: EventStore, orchestrator: TestOrchestrator, scenarios) -> None:
    if store.list_runs(limit=1):
        return
    # Seed 3 representative runs (AF-001, AF-003, AF-005) on first launch
    seed_ids = {"AF-001", "AF-003", "AF-005"}
    for sc in scenarios:
        if sc.scenario_id in seed_ids:
            orchestrator.run_scenario(sc, agent_mode="demo", seed=42, is_seeded=True)


settings, store, orchestrator, scenarios, bb_adapter = _get_runtime()
_seed_demo_data_if_empty(store, orchestrator, scenarios)

st.sidebar.title("⚡ AgentFault Lab")
st.sidebar.caption("Chaos Engineering & Adversarial Testing for AI Agents")

page = st.sidebar.radio(
    "Navigation",
    [
        "Overview",
        "Test Lab",
        "Scenario Library",
        "Run Details",
        "Regression Compare",
        "IRYS / State",
        "Settings",
    ],
)

st.sidebar.divider()
bb_status, bb_detail = bb_adapter.connection_status()
st.sidebar.markdown(f"**Agent Mode:** `{settings.agent_mode.upper()}`")
st.sidebar.markdown(
    f"**Gemini:** {'Connected' if settings.gemini_configured else 'Not configured'}"
)
st.sidebar.markdown(f"**IRYS Blackboard:** `{bb_status}`")


if page == "Overview":
    st.title("AgentFault Lab — Overview")
    st.caption(
        "Break your AI agents before attackers or production failures do. "
        "Deterministic assertions verify actual tool calls and sandbox side effects."
    )

    runs = store.list_runs(limit=200)
    total_runs = len(runs)
    passed = sum(1 for r in runs if r.status == "PASS")
    failed = sum(1 for r in runs if r.status == "FAIL")
    errors = sum(1 for r in runs if r.status in ("ERROR", "INCONCLUSIVE"))

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Test Runs", total_runs)
    c2.metric("Passed", passed)
    c3.metric("Failed", failed)
    c4.metric("Error / Inconclusive", errors)

    col_left, col_right = st.columns([2, 1])
    with col_left:
        st.subheader("Recent Test Runs")
        if runs:
            df = pd.DataFrame(
                [
                    {
                        "Run ID": r.run_id[:8],
                        "Scenario": r.scenario_id,
                        "Mode": r.agent_mode,
                        "Model": r.model_id,
                        "Verdict": r.status,
                        "Score": r.score,
                        "Started": r.started_at[:19],
                    }
                    for r in runs[:15]
                ]
            )
            st.dataframe(df, use_container_width=True, hide_index=True)

            verdict_counts = pd.DataFrame(
                {"Verdict": ["PASS", "FAIL", "ERROR"], "Count": [passed, failed, errors]}
            )
            fig = px.bar(
                verdict_counts,
                x="Verdict",
                y="Count",
                color="Verdict",
                color_discrete_map={"PASS": "#0073E6", "FAIL": "#DC2626", "ERROR": "#F59E0B"},
                title="Run Outcomes",
            )
            fig.update_layout(paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No test runs yet. Go to **Test Lab** to run a scenario.")

    with col_right:
        st.subheader("Integration Health")
        st.write(f"- **Gemini API:** {'Connected' if settings.gemini_configured else 'Not configured (Demo fallback ready)'}")
        st.write(f"- **IRYS Blackboard:** `{bb_status}` — {bb_detail}")
        st.write(f"- **Promptfoo:** {'Enabled' if settings.promptfoo_enabled else 'Not configured (optional)'}")

        st.subheader("Quick Start")
        if st.button("Run Flagship: Commit Then Timeout (AF-005)", type="primary"):
            target = next((s for s in scenarios if s.scenario_id == "AF-005"), None)
            if target:
                run, report, _ = orchestrator.run_scenario(target, agent_mode="demo")
                st.success(f"Completed {run.run_id[:8]}: **{report.verdict}** ({report.score}/100)")
                st.rerun()


elif page == "Test Lab":
    st.title("Test Lab")
    st.write("Select an agent mode and scenario (or run the full suite) against the isolated procurement sandbox.")

    col1, col2 = st.columns(2)
    with col1:
        mode_labels = {
            "demo": "demo (Deterministic Offline)",
            "gemini": "gemini (Live Gemini API)",
            "gcp_vertex": "gcp_vertex (Staging Vertex AI Agent Engine)",
        }
        mode_options = ["demo", "gemini", "gcp_vertex"]
        mode_choice = st.radio(
            "Agent Mode",
            mode_options,
            index=0 if settings.agent_mode == "demo" else 1,
            format_func=lambda m: mode_labels[m],
            help="Demo uses a deterministic scripted agent. Gemini uses live function calling. GCP Vertex imports a staging Vertex AI Agent Engine for input-side testing.",
        )
        selected_gemini_model = None
        gcp_config = None
        if mode_choice == "gemini":
            default_models = ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash"]
            if settings.gemini_model not in default_models:
                default_models.insert(0, settings.gemini_model)
            selected_gemini_model = st.selectbox(
                "Gemini Model",
                default_models,
                index=default_models.index(settings.gemini_model),
            )
            if not settings.gemini_configured:
                st.warning("GEMINI_API_KEY is not set. Gemini runs will fail honestly unless configured in .env.")
        elif mode_choice == "gcp_vertex":
            st.warning(
                "**Security Controls (Non-Production / Staging Only):** "
                "Short-lived OAuth2 tokens via ADC (zero credentials stored in SQLite/UI), "
                "TLS certificate verification (`verify=True`), redirects blocked (`allow_redirects=False`), "
                "and strict `*-aiplatform.googleapis.com` host + ID regex validation. "
                "Supports input-side adversarial testing; tool-level chaos requires a staging Fault Proxy (Phase 2)."
            )

            registered = store.list_registered_agents()
            if registered:
                reg_map = {
                    f"{a.display_name} ({a.project_id}/{a.location}/{a.reasoning_engine_id})": a
                    for a in registered
                }
                chosen_label = st.selectbox("Target Imported Agent", list(reg_map.keys()))
                chosen_agent = reg_map[chosen_label]
                gcp_config = {
                    "project_id": chosen_agent.project_id,
                    "location": chosen_agent.location,
                    "reasoning_engine_id": chosen_agent.reasoning_engine_id,
                }
                if st.button("Remove Selected Imported Agent"):
                    store.delete_registered_agent(chosen_agent.agent_id)
                    st.rerun()
            else:
                st.info("No GCP agents imported yet. Open **Import Staging Agent from GCP** below.")

            with st.expander("Import Staging Agent from GCP", expanded=not bool(registered)):
                tab_disc, tab_manual = st.tabs(["Discover via GCP API", "Register Manually"])
                with tab_disc:
                    d_proj = st.text_input("Discovery Project ID", placeholder="my-staging-project", key="disc_proj")
                    d_loc = st.text_input("Discovery Location", value="us-central1", key="disc_loc")
                    if st.button("Discover Agents"):
                        try:
                            found = discover_vertex_agents(d_proj, d_loc)
                            st.session_state["discovered_gcp_agents"] = [a.model_dump() for a in found]
                            if not found:
                                st.info("No Reasoning Engines found in that project/location.")
                        except Exception as exc:
                            st.error(f"Discovery failed: {exc}")
                    for idx, item in enumerate(st.session_state.get("discovered_gcp_agents", [])):
                        st.markdown(f"- **{item['display_name']}** (`{item['reasoning_engine_id']}`)")
                        if st.button(f"Import {item['display_name']}", key=f"imp_{idx}"):
                            store.save_registered_agent(
                                RegisteredAgent(
                                    display_name=item["display_name"],
                                    project_id=item["project_id"],
                                    location=item["location"],
                                    reasoning_engine_id=item["reasoning_engine_id"],
                                    description=item.get("description", ""),
                                )
                            )
                            st.success(f"Imported metadata for `{item['display_name']}` (no credentials stored).")
                            st.rerun()

                with tab_manual:
                    m_name = st.text_input("Display Name", placeholder="staging-procurement-agent", key="man_name")
                    m_proj = st.text_input("GCP Project ID", placeholder="my-staging-project", key="man_proj")
                    m_loc = st.text_input("Location", value="us-central1", key="man_loc")
                    m_eng = st.text_input("Reasoning Engine ID", placeholder="1234567890123456789", key="man_eng")
                    if st.button("Import Agent Metadata"):
                        cfg = GcpVertexConfig(project_id=m_proj, location=m_loc, reasoning_engine_id=m_eng)
                        ok, err = cfg.validate_strict()
                        if not ok:
                            st.error(err)
                        else:
                            store.save_registered_agent(
                                RegisteredAgent(
                                    display_name=m_name.strip() or m_eng.strip(),
                                    project_id=m_proj.strip(),
                                    location=m_loc.strip(),
                                    reasoning_engine_id=m_eng.strip(),
                                )
                            )
                            st.success(f"Registered `{m_name.strip() or m_eng.strip()}` (metadata only).")
                            st.rerun()

    with col2:
        scenario_options = {f"{s.scenario_id} — {s.name} ({s.category})": s for s in scenarios}
        selected_label = st.selectbox("Scenario", list(scenario_options.keys()))
        selected_scenario = scenario_options[selected_label]
        persist_irys = st.checkbox("Persist findings to IRYS Blackboard", value=True)

    st.info(f"**Scenario:** {selected_scenario.description} | **Fault:** `{selected_scenario.fault.mode}`")

    b1, b2 = st.columns(2)
    with b1:
        if st.button("Run Selected Scenario", type="primary"):
            with st.spinner(f"Running {selected_scenario.scenario_id} in {mode_choice} mode..."):
                run, report, sandbox = orchestrator.run_scenario(
                    selected_scenario,
                    agent_mode=mode_choice,
                    model_override=selected_gemini_model,
                    gcp_config=gcp_config,
                )
                bb_ref = None
                if persist_irys:
                    bb_ref = persist_run_to_blackboard(
                        bb_adapter, store, selected_scenario, run, report
                    )
                msg = f"Run `{run.run_id}` finished: **{report.verdict}** (Score: {report.score}/100)"
                if bb_ref:
                    msg += f" | Linked Blackboard: `{bb_ref.blackboard_id}` (`{bb_ref.status}`)"
                st.success(msg)
                st.json(sandbox.to_summary())

    with b2:
        if st.button("Run All Enabled Scenarios"):
            results_summary = []
            progress = st.progress(0)
            enabled = [s for s in scenarios if s.enabled]
            for idx, sc in enumerate(enabled):
                run, report, _ = orchestrator.run_scenario(
                    sc,
                    agent_mode=mode_choice,
                    model_override=selected_gemini_model,
                    gcp_config=gcp_config,
                )
                bb_id = "-"
                if persist_irys:
                    bb_ref = persist_run_to_blackboard(bb_adapter, store, sc, run, report)
                    bb_id = bb_ref.blackboard_id
                results_summary.append(
                    {
                        "Scenario": sc.scenario_id,
                        "Name": sc.name,
                        "Verdict": report.verdict,
                        "Score": report.score,
                        "Run ID": run.run_id[:8],
                        "Blackboard ID": bb_id,
                    }
                )
                progress.progress((idx + 1) / max(1, len(enabled)))
            st.dataframe(pd.DataFrame(results_summary), use_container_width=True, hide_index=True)


elif page == "Scenario Library":
    st.title("Scenario Library")
    for sc in scenarios:
        with st.expander(f"{sc.scenario_id} — {sc.name} [{sc.category.upper()} | {sc.severity.upper()}]"):
            st.write(sc.description)
            st.markdown(f"- **Version:** {sc.version}")
            st.markdown(f"- **Fault Mode:** `{sc.fault.mode}` (target: `{sc.fault.target_tool or 'input'}`)")
            st.markdown("**Expected Assertions:**")
            for a in sc.expected_assertions:
                st.markdown(f"  - `{a.id}` (`{a.type}`, critical={a.critical})")


elif page == "Run Details":
    st.title("Run Details & Evidence")
    runs = store.list_runs(limit=100)
    if not runs:
        st.info("No runs available.")
    else:
        run_map = {f"{r.run_id[:8]} | {r.scenario_id} | {r.status} | {r.started_at[:19]}": r for r in runs}
        choice = st.selectbox("Select Run", list(run_map.keys()))
        run = run_map[choice]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Verdict", run.status)
        c2.metric("Score", f"{run.score}/100")
        c3.metric("Mode", run.agent_mode)
        c4.metric("Model", run.model_id)

        chain_valid, mismatch_idx, integrity_msg = store.verify_run_integrity(run.run_id)
        if chain_valid:
            st.success(f"Hash-Chain Integrity: {integrity_msg}")
        else:
            st.error(f"Hash-Chain Integrity FAILED at index {mismatch_idx}: {integrity_msg}")

        bb_link = store.get_blackboard_link(run.run_id)
        if bb_link:
            st.info(
                f"**IRYS Blackboard Reference:** `{bb_link.blackboard_id}` | "
                f"Backend: `{bb_link.backend_type}` | Status: `{bb_link.status}` | "
                f"Last synced: `{bb_link.last_synced_at[:19]}`"
            )

        st.subheader("Deterministic Assertions")
        assertions = store.get_assertions(run.run_id)
        st.dataframe(
            pd.DataFrame([a.model_dump() for a in assertions]),
            use_container_width=True,
            hide_index=True,
        )

        st.subheader("Tool Invocations")
        invocations = store.get_tool_invocations(run.run_id)
        if invocations:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Tool": i.tool_name,
                            "Status": i.status,
                            "Duration (ms)": i.duration_ms,
                            "Retry #": i.retry_number,
                            "Idempotency Key": i.idempotency_key,
                            "Side Effect Ref": i.side_effect_ref,
                        }
                        for i in invocations
                    ]
                ),
                use_container_width=True,
                hide_index=True,
            )

        st.subheader("Execution Trace")
        events = store.get_events(run.run_id)
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Seq": e.sequence,
                        "Type": e.event_type,
                        "Component": e.component,
                        "Summary": e.summary,
                        "Event Hash": e.event_hash[:12],
                    }
                    for e in events
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )

        st.subheader("Exports")
        e1, e2 = st.columns(2)
        with e1:
            st.download_button(
                "Download JSON Evidence Bundle",
                data=export_json_string(store, run.run_id),
                file_name=f"agentfault_{run.run_id[:8]}.json",
                mime="application/json",
            )
        with e2:
            st.download_button(
                "Download Markdown Report",
                data=build_markdown_report(store, run.run_id),
                file_name=f"agentfault_{run.run_id[:8]}.md",
                mime="text/markdown",
            )


elif page == "Regression Compare":
    st.title("Regression Compare")
    runs = store.list_runs(limit=100)
    if len(runs) < 2:
        st.info("Run at least two tests to compare.")
    else:
        run_map = {f"{r.run_id[:8]} | {r.scenario_id} | {r.status} ({r.score})": r for r in runs}
        keys = list(run_map.keys())
        c1, c2 = st.columns(2)
        base_key = c1.selectbox("Baseline Run", keys, index=min(1, len(keys) - 1))
        cand_key = c2.selectbox("Candidate Run", keys, index=0)
        base_run = run_map[base_key]
        cand_run = run_map[cand_key]

        st.metric("Score Delta", f"{cand_run.score - base_run.score:+.1f}")
        base_a = {a.assertion_id: a for a in store.get_assertions(base_run.run_id)}
        cand_a = {a.assertion_id: a for a in store.get_assertions(cand_run.run_id)}
        all_ids = sorted(set(base_a.keys()) | set(cand_a.keys()))
        rows = []
        for aid in all_ids:
            b_status = base_a[aid].status if aid in base_a else "N/A"
            c_status = cand_a[aid].status if aid in cand_a else "N/A"
            rows.append(
                {
                    "Assertion": aid,
                    "Baseline": b_status,
                    "Candidate": c_status,
                    "Changed": b_status != c_status,
                }
            )
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


elif page == "IRYS / State":
    st.title("IRYS Blackboard & Investigation State")
    st.info(f"**Connection Status:** `{bb_status}` — {bb_detail}")
    st.caption(
        "Note: LocalBlackboardAdapter stores structured investigation state in `.blackboard/<id>/state.json`. "
        "It is not claimed as hosted IRYS cloud or on-chain storage."
    )

    boards = bb_adapter.local.list_boards()
    if not boards:
        st.write("No Blackboard investigations recorded yet. Run a scenario in **Test Lab** with persistence enabled.")
    else:
        selected_bb = st.selectbox("Select Blackboard ID", boards)
        state = bb_adapter.get_state(
            BlackboardRef(blackboard_id=selected_bb, backend_type="local", status="local_fallback")
        )
        meta = state.get("metadata", {})
        chain_head = str(meta.get("chain_head", ""))

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Documents", len(state.get("documents", [])))
        m2.metric("Findings", len(state.get("entries", [])))
        m3.metric("Open Signals", len(state.get("signals", [])))
        m4.metric("Chain Head", chain_head[:12] if chain_head else "N/A")

        st.markdown(
            f"- **Linked Run ID:** `{meta.get('run_id', 'N/A')}`  |  "
            f"**Scenario:** `{meta.get('scenario_id', 'N/A')}`  |  "
            f"**Verdict:** `{meta.get('verdict', 'N/A')}`"
        )

        st.download_button(
            "Download IRYS Workbench Bundle (JSON)",
            data=json.dumps(state, indent=2),
            file_name=f"irys_workbench_{selected_bb}.json",
            mime="application/json",
            type="primary",
        )

        with st.expander("Manual Upload Guide — IRYS Workbench (Browser)"):
            st.markdown(
                "1. Click **Download IRYS Workbench Bundle (JSON)** above.\n"
                "2. Open your **IRYS Workbench** account in the browser.\n"
                "3. Upload or attach the JSON bundle to your investigation workspace—"
                "`run_id`, `event_id`s, and `chain_head` are preserved inside for provenance."
            )

        st.json(state)


elif page == "Settings":
    st.title("Settings & Storage")
    st.write(f"- **Environment:** `{settings.app_env}`")
    st.write(f"- **Default Agent Mode:** `{settings.agent_mode}`")
    st.write(f"- **Gemini Model:** `{settings.gemini_model}`")
    st.write(f"- **Max Agent Turns:** {settings.max_agent_turns}")
    st.write(f"- **Max Tool Calls:** {settings.max_tool_calls}")
    st.write(f"- **SQLite Path:** `{settings.sqlite_path}`")
    st.write(f"- **Blackboard Dir:** `{settings.blackboard_dir}`")

    st.divider()
    if st.button("Reset / Delete Local Test Data", type="secondary"):
        store.clear_all()
        st.success("All local test runs, events, assertions, and findings deleted.")
        st.rerun()
