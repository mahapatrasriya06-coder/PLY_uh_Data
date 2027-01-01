"""
DataForge Web — Streamlit UI for the DataForge pipeline.

Run with:
    streamlit run web/app.py
or:
    dataforge web

Wraps the existing pipeline (loader → profiler → runner → exporters) with a
browser UI: upload/pick a CSV, run the pipeline, inspect profile/steps/results,
embed the HTML report, and download all outputs. Past runs are browsable from
the History tab via saved pipeline states.

Note: approval always runs in auto mode here — the interactive approval flow
uses terminal (Rich) prompts which cannot render in a browser.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

# ----------------------------------------------------------------------------
# Project setup
# ----------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pipeline.core.config import settings  # noqa: E402
from pipeline.core.runner import PipelineRunner  # noqa: E402
from pipeline.core.state import PipelineState, StateManager  # noqa: E402
from pipeline.domain.registry import DomainRegistry  # noqa: E402
from pipeline.ingestion.loader import load_csv  # noqa: E402
from pipeline.ingestion.profiler import profile_dataframe  # noqa: E402

UPLOAD_DIR = PROJECT_ROOT / "data" / "uploads"

st.set_page_config(
    page_title="DataForge",
    page_icon="⚒️",
    layout="wide",
    initial_sidebar_state="expanded",
)


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------


def get_config():
    return settings.load_pipeline_config()


def get_state_manager() -> StateManager:
    return StateManager(PROJECT_ROOT / get_config().approval.state_dir)


def get_output_paths(pipeline_id: str) -> dict[str, Path]:
    """Resolve generated output file paths for a pipeline id."""
    out = get_config().output
    dash = PROJECT_ROOT / out.dashboard_dir
    front = PROJECT_ROOT / out.frontend_dir
    rep = PROJECT_ROOT / out.report_dir
    return {
        "parquet": dash / f"{pipeline_id}.parquet",
        "csv": dash / f"{pipeline_id}.csv",
        "kpis_parquet": dash / f"{pipeline_id}_kpis.parquet",
        "frontend_json": front / f"{pipeline_id}.json",
        "html_report": rep / f"{pipeline_id}.html",
        "md_report": rep / f"{pipeline_id}.md",
    }


def fmt_number(value: Any) -> str:
    """Human-friendly number formatting for KPI metrics."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)):
        v = float(value)
        if v == int(v) and abs(v) < 1_000_000:
            return f"{int(v):,}"
        for suffix, threshold in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
            if abs(v) >= threshold:
                return f"{v / threshold:,.2f}{suffix}"
        return f"{v:,.2f}"
    return str(value)


def safe_upload_name(filename: str) -> str:
    """Sanitize an uploaded filename for storage."""
    name = Path(filename).name
    name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return name or "upload.csv"


@st.cache_data(show_spinner=False)
def load_and_profile(path_str: str, mtime: float):
    """Load a CSV and profile it (cached on path + mtime) for the UI."""
    df = load_csv(Path(path_str))
    profile = profile_dataframe(df, path_str)
    return df, profile


def profile_display_frame(profile) -> pd.DataFrame:
    """Build a display DataFrame from a DataProfile for st.dataframe."""
    rows = []
    for c in profile.columns_profile:
        stats = ""
        if c.inferred_type == "numeric":
            stats = f"μ={c.mean:.2f} σ={c.std:.2f} [{c.min:.2f}, {c.max:.2f}]"
        elif c.inferred_type == "categorical":
            stats = f"{c.unique_count} categories"
        elif c.inferred_type == "datetime":
            stats = f"{c.date_range_days} days" if c.date_range_days else "—"
        flags = [
            flag
            for flag, on in (
                ("CONST", c.is_constant),
                ("UNIQUE", c.is_unique),
                ("PK?", c.is_primary_key_candidate),
                (f"OUTLIERS({c.outlier_pct:.1f}%)", c.has_outliers),
            )
            if on
        ]
        rows.append(
            {
                "column": c.name,
                "dtype": c.dtype,
                "inferred": c.inferred_type,
                "nulls_%": round(c.null_pct, 1),
                "unique_%": round(c.unique_pct, 1),
                "stats": stats,
                "flags": ", ".join(flags) or "—",
            }
        )
    return pd.DataFrame(rows)


# ----------------------------------------------------------------------------
# Tab renderers
# ----------------------------------------------------------------------------


def render_profile_tab(state: PipelineState):
    profile = state.profile or {}

    score = float(profile.get("quality_score", 0) or 0)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Quality score", f"{score:.1f}/100")
    c2.metric("Rows", fmt_number(profile.get("rows")))
    c3.metric("Columns", fmt_number(profile.get("columns")))
    c4.metric("Duplicates", fmt_number(profile.get("duplicate_rows")))
    c5.metric("Memory (MB)", f"{float(profile.get('memory_mb', 0) or 0):.2f}")

    issues = profile.get("quality_issues") or []
    if issues:
        with st.expander(f"⚠️ Quality issues ({len(issues)})", expanded=True):
            for issue in issues:
                st.markdown(f"- {issue}")
    else:
        st.success("No quality issues detected by the profiler.")

    # Column-level detail: profile the raw input again (cached) for display
    input_file = state.input_file
    if input_file and Path(input_file).exists():
        mtime = Path(input_file).stat().st_mtime
        try:
            df, full_profile = load_and_profile(input_file, mtime)
            st.subheader("Input data preview")
            st.dataframe(df.head(50), width="stretch")
            st.subheader("Column profiles")
            st.dataframe(profile_display_frame(full_profile), width="stretch", hide_index=True)
        except Exception as e:  # pragma: no cover - UI robustness
            st.warning(f"Could not re-profile input for display: {e}")
    else:
        st.info("Input file no longer exists on disk — showing pipeline summary only.")


def render_steps_tab(state: PipelineState):
    plans = state.step_plans or []
    results = state.step_results or []

    st.subheader(f"Planned steps ({len(plans)})")
    if plans:
        plan_df = pd.DataFrame(
            [
                {
                    "step": p.get("step_type", "?"),
                    "description": p.get("description", ""),
                    "params": json.dumps(p.get("params") or {}),
                }
                for p in plans
            ]
        )
        st.dataframe(plan_df, width="stretch", hide_index=True)
    else:
        st.info("No steps were planned.")

    st.subheader(f"Step results ({len(results)})")
    if results:
        result_rows = []
        for r in results:
            result_rows.append(
                {
                    "step": r.get("step_type", r.get("name", "?")),
                    "status": r.get("status", ""),
                    "input shape": "×".join(map(str, r.get("input_shape") or [])),
                    "output shape": "×".join(map(str, r.get("output_shape") or [])),
                    "message": (r.get("error") or r.get("message") or "")[:200],
                }
            )
        result_df = pd.DataFrame(result_rows)

        def color_status(val: str) -> str:
            return "color: green" if val == "completed" else "color: red"

        st.dataframe(
            result_df.style.map(color_status, subset=["status"]),
            width="stretch",
            hide_index=True,
        )
    else:
        st.info("No steps were executed (pipeline may have failed before execution).")

    approvals = state.approvals or []
    if approvals:
        with st.expander("Approval decisions"):
            for a in approvals:
                icon = "✅" if a.get("approved") else "❌"
                st.markdown(f"{icon} `{a.get('step_plan_name')}` — mode: {a.get('mode', '?')}")


def _render_frontend_json(pid: str):
    """Render KPIs, timeseries, and chart configs from the frontend JSON export."""
    paths = get_output_paths(pid)
    json_path = paths["frontend_json"]
    if not json_path.exists():
        st.info("No frontend JSON export found for this run.")
        return

    payload = json.loads(json_path.read_text())

    kpis = payload.get("kpis") or {}
    if kpis:
        st.subheader("KPIs")
        items = list(kpis.items())
        cols = st.columns(min(5, max(len(items), 1)))
        for i, (key, value) in enumerate(items):
            with cols[i % len(cols)]:
                st.metric(key.replace("_", " ").title(), fmt_number(value))

    timeseries = payload.get("timeseries") or []
    if timeseries:
        st.subheader("Timeseries")
        ts = pd.DataFrame(timeseries)
        pivot = ts.pivot_table(index="date", columns="metric", values="value", aggfunc="mean")
        pivot.index = pd.to_datetime(pivot.index, errors="coerce")
        pivot = pivot.sort_index()
        st.line_chart(pivot)

    charts = payload.get("charts") or []
    available = [c for c in charts if c.get("available")]
    if available:
        with st.expander(f"Chart configs ({len(available)}/{len(charts)} available)"):
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "type": c.get("type"),
                            "x": c.get("x"),
                            "y": c.get("y"),
                            "group_by": c.get("group_by") or "—",
                        }
                        for c in charts
                    ]
                ),
                width="stretch",
                hide_index=True,
            )

    entities = payload.get("entities") or {}
    if entities:
        with st.expander("Entities"):
            for name, values in entities.items():
                st.markdown(f"**{name}** ({len(values)}): {', '.join(values[:20])}{'…' if len(values) > 20 else ''}")


def render_results_tab(state: PipelineState):
    if state.current_stage != "completed":
        st.error(f"Pipeline did not complete — stage: `{state.current_stage}`")
        if state.error:
            st.code(str(state.error))
        return

    pid = state.pipeline_id
    domain = state.domain or {}

    c1, c2, c3 = st.columns(3)
    c1.metric("Pipeline ID", pid)
    c2.metric("Domain", str(domain.get("name", "—")))
    c3.metric("Confidence", f"{float(domain.get('confidence', 0) or 0):.2f}")

    tab_kpis, tab_preview, tab_report = st.tabs(["📈 KPIs & Charts", "🔎 Cleaned data", "📄 HTML report"])

    with tab_kpis:
        _render_frontend_json(pid)

    with tab_preview:
        paths = get_output_paths(pid)
        preview_path = paths["csv"] if paths["csv"].exists() else paths["parquet"]
        if preview_path.exists():
            try:
                df = pd.read_parquet(preview_path) if preview_path.suffix == ".parquet" else pd.read_csv(
                    preview_path
                )
                st.dataframe(df.head(100), width="stretch")
                st.caption(f"Showing first 100 of {len(df):,} rows ({len(df.columns)} columns)")
            except Exception as e:  # pragma: no cover
                st.warning(f"Could not load output preview: {e}")
        else:
            st.info("No dashboard output found for this run.")

    with tab_report:
        report_path = get_output_paths(pid)["html_report"]
        if report_path.exists():
            st.iframe(report_path, height=900)
        else:
            st.info("No HTML report found for this run.")


def render_downloads_tab(state: PipelineState):
    if state.current_stage != "completed":
        st.info("Run the pipeline to completion to generate downloadable outputs.")
        return

    paths = get_output_paths(state.pipeline_id)
    labels = {
        "Cleaned data (CSV)": "csv",
        "Cleaned data (Parquet)": "parquet",
        "KPI summary (Parquet)": "kpis_parquet",
        "Frontend metadata (JSON)": "frontend_json",
        "HTML report": "html_report",
        "Markdown report": "md_report",
    }
    cols = st.columns(3)
    for i, (label, key) in enumerate(labels.items()):
        path = paths[key]
        with cols[i % 3]:
            if path.exists():
                st.download_button(
                    f"⬇️ {label}",
                    data=path.read_bytes(),
                    file_name=path.name,
                    key=f"dl_{state.pipeline_id}_{key}",
                )
            else:
                st.caption(f"{label}: not generated")


def render_history_tab():
    st.subheader("Past pipeline runs")
    states = get_state_manager().list_states()
    if not states:
        st.info("No saved pipeline states yet.")
        return

    rows = [
        {
            "pipeline_id": s.pipeline_id,
            "created": s.created_at[:19].replace("T", " "),
            "input": s.input_file,
            "stage": s.current_stage,
            "domain": (s.domain or {}).get("name", "—"),
        }
        for s in states
    ]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)

    options = {s.pipeline_id: s for s in states}
    choice = st.selectbox("View a past run", ["—"] + list(options.keys()))
    if choice != "—" and st.button("Load into results", key="load_history"):
        st.session_state["current_state"] = options[choice]
        st.rerun()


# ----------------------------------------------------------------------------
# Sidebar — input & run
# ----------------------------------------------------------------------------


def sidebar() -> tuple[Path | None, str | None, bool]:
    st.sidebar.title("⚒️ DataForge")
    st.sidebar.caption("CSV → trusted data products")

    source = st.sidebar.radio("Data source", ["Existing file", "Upload CSV"])

    file_path: Path | None = None
    if source == "Existing file":
        raw_dir = PROJECT_ROOT / "data" / "raw"
        files = sorted(raw_dir.glob("*.csv")) if raw_dir.exists() else []
        if files:
            choice = st.sidebar.selectbox("CSV file", [str(f.relative_to(PROJECT_ROOT)) for f in files])
            file_path = PROJECT_ROOT / choice
        else:
            st.sidebar.warning("No CSV files found in data/raw/")
    else:
        upload = st.sidebar.file_uploader("Upload a CSV", type=["csv"])
        if upload is not None:
            UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
            dest = UPLOAD_DIR / safe_upload_name(upload.name)
            dest.write_bytes(upload.getbuffer())
            file_path = dest
            st.sidebar.success(f"Saved to {dest.relative_to(PROJECT_ROOT)}")

    registry = DomainRegistry(PROJECT_ROOT / "domains")
    domain_choice = st.sidebar.selectbox("Domain", ["Auto-detect"] + registry.names())
    domain_override = None if domain_choice == "Auto-detect" else domain_choice

    st.sidebar.info(
        "Approval runs in **auto** mode in the web UI (interactive approval "
        "requires the terminal CLI)."
    )

    run_clicked = st.sidebar.button("🚀 Run pipeline", type="primary", width="stretch")
    return file_path, domain_override, run_clicked


def run_pipeline(file_path: Path, domain_override: str | None):
    runner = PipelineRunner(
        file_path=str(file_path),
        domain_override=domain_override,
        auto_mode=True,
        project_root=PROJECT_ROOT,
    )
    with st.spinner(f"Running pipeline on {file_path.name}…"):
        state = runner.run()
    st.session_state["current_state"] = state


# ----------------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------------


def main():
    file_path, domain_override, run_clicked = sidebar()

    if run_clicked:
        if file_path is None:
            st.error("Provide a CSV file (upload or select from data/raw) before running.")
        else:
            run_pipeline(file_path, domain_override)

    state: PipelineState | None = st.session_state.get("current_state")

    st.title("⚒️ DataForge")
    st.caption("Enterprise data pipeline: CSV → trusted data products")

    if state is None:
        st.info("Pick a CSV in the sidebar and click **Run pipeline** to get started.")
        st.stop()

    if state.current_stage == "failed":
        st.error(f"Pipeline failed at stage `{state.current_stage}`")
        if state.error:
            st.code(str(state.error))

    tab_profile, tab_steps, tab_results, tab_downloads, tab_history = st.tabs(
        ["📊 Profile", "🧩 Steps", "✅ Results", "⬇️ Downloads", "🕘 History"]
    )
    with tab_profile:
        render_profile_tab(state)
    with tab_steps:
        render_steps_tab(state)
    with tab_results:
        render_results_tab(state)
    with tab_downloads:
        render_downloads_tab(state)
    with tab_history:
        render_history_tab()


if __name__ == "__main__":
    main()
