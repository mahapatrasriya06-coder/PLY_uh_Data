"""
PipelineRunner — Orchestrates the full data pipeline: profile → domain → plan → approve → execute → output

Follows the linear staged architecture with state persistence at each stage, enabling
resume capability and human review.
"""

from pathlib import Path
from typing import Any, cast

import pandas as pd

from pipeline.core.approval import ApprovalManager
from pipeline.core.config import settings
from pipeline.core.logger import get_logger
from pipeline.core.state import PipelineState, StateManager
from pipeline.domain.detector import detect_domain
from pipeline.domain.registry import DomainRegistry
from pipeline.ingestion.loader import load_csv
from pipeline.ingestion.profiler import DataProfile, profile_dataframe
from pipeline.steps.base import StepPlan, StepRegistry

# Import step modules so @StepRegistry.register decorators execute
from pipeline.steps.cleaning import (
    duplicates,  # noqa: F401
    missing_values,  # noqa: F401
    type_conversion,  # noqa: F401
)
from pipeline.steps.preprocessing import (
    datetime_features,  # noqa: F401
    feature_engineering,  # noqa: F401
    outliers,  # noqa: F401
    scaling,  # noqa: F401
)
from pipeline.steps.validation import (
    business_rules,  # noqa: F401
    categorization,  # noqa: F401
    data_quality_tests,  # noqa: F401
    schema_validation,  # noqa: F401
)

logger = get_logger(__name__)


# Mapping from step type to default params (used when planning)
STEP_CONFIG_MAP = {
    "missing_values": {"strategy": "auto"},
    "duplicates": {},
    "type_conversion": {"datetime_columns": [], "numeric_columns": []},
    "outliers": {"method": "iqr", "action": "flag", "threshold": 1.5},
    "datetime_features": {},
    "feature_engineering": {},
    "scaling": {"method": "robust"},
    "business_rules": {},
    "schema_validation": {},
    "data_quality_tests": {},
    "categorization": {},
    "interpolation": {},
    "anomaly_detection": {},
}


class PipelineRunner:
    """Orchestrates the full data pipeline stages."""

    def __init__(
        self,
        file_path: str,
        domain_override: str | None = None,
        auto_mode: bool = False,
        project_root: Path | None = None,
        resume_id: str | None = None,
    ):
        self.file_path = file_path
        self.domain_override = domain_override
        self.auto_mode = auto_mode
        self.resume_id = resume_id

        # Project root: find by walking up from this file until we see pyproject.toml
        if project_root is None:
            project_root = Path(__file__).resolve()
            for parent in project_root.parents:
                if (parent / "pyproject.toml").exists():
                    project_root = parent
                    break
            else:
                project_root = Path.cwd()
        self.project_root = Path(project_root)

        self.config = settings.load_pipeline_config()
        self.domains_dir = self.project_root / "domains"
        self.state_manager = StateManager(self.project_root / self.config.approval.state_dir)

        # Pipeline state
        self.df: pd.DataFrame | None = None
        self.profile: DataProfile | None = None
        self.domain: str | None = None
        self.step_plans: list[StepPlan] = []
        self.approvals: list[dict[str, Any]] = []
        self.step_results: list[dict[str, Any]] = []
        self.final_df: pd.DataFrame | None = None

        # Resume from an existing state, or create a fresh one
        if self.resume_id:
            existing = self.state_manager.load(self.resume_id)
            if existing is None:
                raise ValueError(f"Cannot resume: state '{self.resume_id}' not found")
            self.pipeline_id = self.resume_id
            self.file_path = existing.input_file or self.file_path
            logger.info(f"Resuming pipeline: {self.resume_id} (last stage: {existing.current_stage})")
        else:
            state = self.state_manager.create_state(
                self.file_path,
                {"domain_override": self.domain_override, "auto_mode": self.auto_mode},
            )
            self.pipeline_id = state.pipeline_id

    # ------------------------------------------------------------------
    # Orchestration
    # ------------------------------------------------------------------

    def run(self) -> PipelineState:
        """Execute the full pipeline from start to finish.

        When resuming, stages already completed (recorded in state) are skipped.
        """
        logger.info(f"Pipeline started: {self.pipeline_id}")

        stages = [
            ("ingest", self._stage_ingest),
            ("profile", self._stage_profile),
            ("detect_domain", self._stage_detect_domain),
            ("plan_steps", self._stage_plan_steps),
            ("approve", self._stage_approve),
            ("execute", self._stage_execute),
            ("output", self._stage_output),
        ]

        state = self.state_manager.load(self.pipeline_id)
        if state is None:
            raise RuntimeError(f"State '{self.pipeline_id}' vanished — cannot run pipeline")

        # Determine resume point: skip stages already completed in a prior run
        resume_after = None
        if self.resume_id and state.current_stage not in ("initialized", "failed", None):
            completed = [name for name, _ in stages]
            if state.current_stage in completed:
                resume_after = completed.index(state.current_stage)
                logger.info(f"Skipping stages completed before: up to '{state.current_stage}'")

        try:
            for i, (stage_name, stage_fn) in enumerate(stages):
                if resume_after is not None and i <= resume_after:
                    continue
                state.current_stage = stage_name
                self.state_manager.save(state)
                logger.info(f"STAGE: {stage_name}")
                stage_fn(state)

            state.current_stage = "completed"
            state.error = None
            self.state_manager.save(state)
            logger.info(f"Pipeline completed: {self.pipeline_id}")
        except Exception as e:
            logger.error(f"Pipeline failed at stage '{state.current_stage}': {e}")
            state.current_stage = "failed"
            state.error = str(e)
            self.state_manager.save(state)

        # Return the latest state
        final_state = self.state_manager.load(self.pipeline_id)
        if final_state is None:
            raise RuntimeError(f"State '{self.pipeline_id}' vanished after run")
        return final_state

    # ------------------------------------------------------------------
    # Stage implementations
    # ------------------------------------------------------------------

    def _stage_ingest(self, state: PipelineState):
        """STAGE 1: Ingest CSV file."""
        self.df = load_csv(self.file_path)
        logger.info(f"Loaded: {self.file_path} ({self.df.shape[0]} rows × {self.df.shape[1]} columns)")

    def _stage_profile(self, state: PipelineState):
        """STAGE 2: Profile the data."""
        self.profile = profile_dataframe(self.df, self.file_path)
        logger.info(f"Profile: quality_score={self.profile.quality_score:.1f}/100")

        state.profile = _jsonify({
            "rows": self.profile.rows,
            "columns": self.profile.columns,
            "memory_mb": round(float(self.profile.memory_mb), 4),
            "duplicate_rows": int(self.profile.duplicate_rows),
            "duplicate_pct": round(float(self.profile.duplicate_pct), 2),
            "quality_score": float(self.profile.quality_score),
            "quality_issues": list(self.profile.quality_issues),
        })
        self.state_manager.save(state)

    def _stage_detect_domain(self, state: PipelineState):
        """STAGE 3: Detect domain from data profile."""
        if self.profile is None:
            raise RuntimeError("Profile stage did not run — cannot detect domain")

        registry = DomainRegistry(self.domains_dir)

        if self.domain_override:
            self.domain = self.domain_override
            confidence = 1.0
            method = "override"
        else:
            result = detect_domain(
                self.profile,
                registry,
                confidence_threshold=self.config.domain_detection.confidence_threshold,
            )
            self.domain = result.domain
            confidence = result.confidence
            method = result.method

        state.domain = _jsonify({"name": self.domain, "confidence": float(confidence), "method": method})
        self.state_manager.save(state)
        logger.info(f"Domain: {self.domain} (confidence: {confidence:.2f}, method: {method})")

    def _stage_plan_steps(self, state: PipelineState):
        """STAGE 4: Plan steps based on detected domain."""
        if not self.domain:
            raise RuntimeError("Domain stage did not run — cannot plan steps")

        registry = DomainRegistry(self.domains_dir)
        domain_config = registry.get(self.domain)

        # Fallback to "custom" template if domain has no config (e.g., "generic")
        if not domain_config and self.domain != "custom":
            logger.warning(f"No config for domain '{self.domain}' — falling back to 'custom'")
            domain_config = registry.get("custom")

        if not domain_config:
            raise ValueError(f"No domain config found for '{self.domain}'")

        # Auto-detect columns from the profile for smart step configuration
        datetime_cols = [
            c.name for c in self.profile.columns_profile
            if c.inferred_type == "datetime" and c.name not in ("quantity", "price")
        ] if self.profile else []
        # Columns whose values look like quantities/prices (for feature engineering)
        revenue_cols = [
            c.name for c in self.profile.columns_profile
            if any(kw in c.name.lower() for kw in ("quantity", "qty", "amount", "price", "cost"))
        ] if self.profile else []
        # First string-ish column suitable for categorization
        cat_col = None
        if self.profile:
            for c in self.profile.columns_profile:
                if c.inferred_type in ("categorical", "text", "id") and "id" not in c.name.lower():
                    cat_col = c.name
                    break

        dynamic_config = dict(STEP_CONFIG_MAP)
        dynamic_config["type_conversion"] = {
            "datetime_columns": datetime_cols,
            "numeric_columns": [],
        }
        dynamic_config["datetime_features"] = {"datetime_columns": datetime_cols}
        if len(revenue_cols) >= 2:
            dynamic_config["feature_engineering"] = {"revenue_columns": revenue_cols[:2]}
        if cat_col:
            dynamic_config["categorization"] = {"column": cat_col}

        self.step_plans = []
        for step_name in domain_config.typical_steps:
            params = dynamic_config.get(step_name)
            if params is None:
                logger.warning(f"No default params for step '{step_name}' — skipping")
                continue
            try:
                plan = StepRegistry.create_plan(step_name, **cast(dict, params))
                self.step_plans.append(plan)
            except Exception as e:
                logger.warning(f"Could not plan step '{step_name}': {e}")

        state.step_plans = _jsonify([
            {"name": p.name, "step_type": p.step_type, "description": p.description, "params": p.params}
            for p in self.step_plans
        ])
        self.state_manager.save(state)
        logger.info(f"Planned {len(self.step_plans)} steps: {[p.step_type for p in self.step_plans]}")

    def _stage_approve(self, state: PipelineState):
        """STAGE 5: Interactive approval or auto-approval."""
        manager = ApprovalManager(self.state_manager, auto_mode=self.auto_mode)
        self.approvals = manager.request_approval(self.step_plans)

        approved_names = {a["step_plan_name"] for a in self.approvals if a["approved"]}
        state.approvals = _jsonify(self.approvals)
        self.state_manager.save(state)
        logger.info(f"Approved {len(approved_names)}/{len(self.step_plans)} steps")

    def _stage_execute(self, state: PipelineState):
        """STAGE 6: Execute all approved steps sequentially."""
        if self.df is None:
            raise RuntimeError("Ingest stage did not run — no DataFrame to execute on")

        approved_names = {a["step_plan_name"] for a in self.approvals if a["approved"]}

        df = self.df.copy()
        self.step_results = []

        for plan in self.step_plans:
            if plan.name not in approved_names:
                logger.info(f"Skipping rejected step: {plan.step_type}")
                continue

            logger.info(f"Executing: {plan.step_type}")
            input_shape = df.shape
            try:
                step = StepRegistry.create_instance(plan.step_type, **plan.params)
                df = step.execute(df)
                metrics = step.get_metrics() if hasattr(step, "get_metrics") else {}

                # Make metrics JSON/YAML-serializable
                result = {
                    "name": plan.name,
                    "step_type": plan.step_type,
                    "status": "completed",
                    "input_shape": list(input_shape),
                    "output_shape": list(df.shape),
                    "message": "completed",
                    "metrics": _jsonify(metrics),
                    "error": None,
                }
            except Exception as e:
                logger.error(f"Step '{plan.step_type}' failed: {e}")
                result = {
                    "name": plan.name,
                    "step_type": plan.step_type,
                    "status": "failed",
                    "input_shape": list(input_shape),
                    "output_shape": list(input_shape),
                    "message": str(e),
                    "metrics": {},
                    "error": str(e),
                }
                # Continue with remaining steps rather than aborting pipeline

            self.step_results.append(result)

        self.final_df = df
        state.step_results = _jsonify(self.step_results)
        self.state_manager.save(state)
        logger.info(f"Execution complete. Final shape: {df.shape}")

    def _stage_output(self, state: PipelineState):
        """STAGE 7: Export outputs via DataExporter + ReportGenerator."""
        from pipeline.output.exporter import DataExporter
        from pipeline.output.report_generator import ReportGenerator

        # Load domain layout (KPI/chart config) if available
        domain_layout = None
        try:
            if self.domain:
                registry = DomainRegistry(self.domains_dir)
                domain_config = registry.get(self.domain)
                if domain_config:
                    domain_layout = domain_config.dashboard_layout
        except Exception as e:
            logger.warning(f"Could not load domain layout: {e}")

        # --- Data export (Parquet wide/tidy/KPIs/partitioned + frontend JSON) ---
        exporter = DataExporter(self.project_root, self.config.output)
        export_result = exporter.export(
            pipeline_id=self.pipeline_id,
            df=self.final_df,
            domain_name=self.domain,
            domain_layout=domain_layout,
            profile=state.profile,
            input_file=self.file_path,
            raw_df=getattr(self, "df", None),
        )
        written = list(export_result["written"])
        for err in export_result.get("errors", []):
            logger.warning(f"Export issue: {err}")

        # --- Reports (HTML via Jinja2 + Markdown fallback) ---
        if self.config.output.generate_report:
            reporter = ReportGenerator(self.project_root, self.config.output.report_dir)
            context = reporter.build_context(
                pipeline_id=self.pipeline_id,
                input_file=self.file_path,
                status="completed",  # reports are generated at the final stage
                domain=state.domain,
                profile=state.profile,
                step_results=state.step_results,
                kpis=export_result.get("kpis"),
                preview_df=self.final_df,
            )
            written.append(reporter.generate_html(context))
            written.append(reporter.generate_markdown(context))

        logger.info(f"Wrote {len(written)} output files")


# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------


def _jsonify(obj):
    """Recursively convert numpy/pandas values to JSON-safe primitives."""
    import numpy as np

    if isinstance(obj, dict):
        return {str(k): _jsonify(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonify(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj)
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return str(obj)


