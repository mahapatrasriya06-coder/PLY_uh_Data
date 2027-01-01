"""
DataForge test suite — Day 6

Covers: loader, profiler, domain registry/detector, all step types,
step registry, state manager, approval manager, pipeline runner,
exporter, and report generator.

Run: pytest tests/ -v   (or: make test)
"""

import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

# ----------------------------------------------------------------------
# Fixtures
# ----------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

SAMPLE_CSV_TEXT = """date,store_id,product_id,quantity,price
2024-01-01,S001,P001,5,10.50
2024-01-01,S001,P002,3,25.00
2024-01-02,S002,P001,2,10.50
2024-01-02,S002,P003,1,100.00
2024-01-03,S001,P001,4,10.50
"""

COMPLEX_CSV_TEXT = """date,store_id,product_id,quantity,price,category
2024-01-01,S001,P001,5,10.50,Electronics
2024-01-02,S002,P002,3,25.00,Clothing
2024-01-03,S003,P003,,10.50,Food
2024-01-04,S001,P001,2,,Electronics
2024-01-05,S002,P002,7,99.99,Clothing
2024-01-01,S001,P001,5,10.50,Electronics
"""


@pytest.fixture
def sample_csv(tmp_path) -> Path:
    p = tmp_path / "sample.csv"
    p.write_text(SAMPLE_CSV_TEXT)
    return p


@pytest.fixture
def complex_csv(tmp_path) -> Path:
    p = tmp_path / "complex.csv"
    p.write_text(COMPLEX_CSV_TEXT)
    return p


@pytest.fixture
def sample_df() -> pd.DataFrame:
    return pd.read_csv(
        Path(__file__).resolve().parent.parent / "data/raw/sample.csv"
    )


@pytest.fixture
def tmp_project(tmp_path) -> Path:
    """A minimal project root with domains/ copied in (for runner tests)."""
    domains_src = PROJECT_ROOT / "domains"
    shutil.copytree(domains_src, tmp_path / "domains")
    return tmp_path


# ----------------------------------------------------------------------
# 1. Loader
# ----------------------------------------------------------------------

class TestLoader:
    def test_load_csv_basic(self, sample_csv):
        from pipeline.ingestion.loader import load_csv

        df = load_csv(sample_csv)
        assert df.shape == (5, 5)
        assert list(df.columns) == ["date", "store_id", "product_id", "quantity", "price"]

    def test_load_csv_semicolon_delimiter(self, tmp_path):
        from pipeline.ingestion.loader import CSVLoader

        p = tmp_path / "semi.csv"
        p.write_text("a;b;c\n1;2;3\n4;5;6")
        loader = CSVLoader()
        df = loader.load(p)
        assert df.shape == (2, 3)

    def test_load_csv_chunked(self, sample_csv):
        from pipeline.ingestion.loader import CSVLoader

        loader = CSVLoader(chunk_size=2)
        chunks = list(loader.load_chunked(sample_csv))
        assert len(chunks) == 3  # 5 rows / 2
        assert sum(len(c) for c in chunks) == 5


# ----------------------------------------------------------------------
# 2. Profiler
# ----------------------------------------------------------------------

class TestProfiler:
    def test_profile_shape_and_score(self, sample_df):
        from pipeline.ingestion.profiler import profile_dataframe

        profile = profile_dataframe(sample_df, "sample.csv")
        assert profile.rows == 5
        assert profile.columns == 5
        assert 0 <= profile.quality_score <= 100

    def test_profile_type_inference(self, sample_df):
        from pipeline.ingestion.profiler import infer_type

        assert infer_type(sample_df["quantity"]) in ("numeric", "datetime", "id", "text", "categorical")
        s = pd.Series(["a", "b", "c", "d"])
        assert infer_type(s) in ("text", "categorical")

    def test_profile_detects_duplicates(self, complex_csv):
        from pipeline.ingestion.loader import load_csv
        from pipeline.ingestion.profiler import profile_dataframe

        df = load_csv(complex_csv)
        profile = profile_dataframe(df, str(complex_csv))
        assert profile.duplicate_rows >= 1

    def test_profile_empty_dataframe(self, tmp_path):
        """Regression: empty CSV (headers only) must not divide by zero."""
        from pipeline.ingestion.profiler import profile_dataframe

        empty_df = pd.DataFrame(columns=["a", "b", "c"])
        profile = profile_dataframe(empty_df, "empty.csv")
        assert profile.rows == 0
        assert profile.duplicate_pct == 0.0

    def test_profile_unnamed_series(self):
        """Regression: infer_type must handle Series without a name."""
        from pipeline.ingestion.profiler import infer_type

        s = pd.Series(["a", "b", "c"])
        assert infer_type(s) in ("text", "categorical")

    def test_runner_empty_csv(self, tmp_project):
        """Regression: pipeline must complete (not crash) on headers-only CSV."""
        from pipeline.core.runner import PipelineRunner

        empty_csv = tmp_project / "empty.csv"
        empty_csv.write_text("date,value,category\n")

        runner = PipelineRunner(
            file_path=str(empty_csv),
            auto_mode=True,
            project_root=tmp_project,
        )
        state = runner.run()
        assert state.current_stage == "completed"


# ----------------------------------------------------------------------
# 3. Domain registry & detector
# ----------------------------------------------------------------------

class TestDomain:
    def test_registry_loads_domains(self):
        from pipeline.domain.registry import DomainRegistry

        registry = DomainRegistry(PROJECT_ROOT / "domains")
        names = registry.names()
        assert "retail_sales" in names
        assert "financial_transactions" in names
        assert "iot_sensor" in names
        assert "custom" in names

    def test_registry_dashboard_layout(self):
        from pipeline.domain.registry import DomainRegistry

        registry = DomainRegistry(PROJECT_ROOT / "domains")
        retail = registry.get("retail_sales")
        assert retail.dashboard_layout
        assert "kpis" in retail.dashboard_layout
        assert len(retail.dashboard_layout["kpis"]) > 0

    def test_detector_scores_retail(self, sample_df):
        from pipeline.domain.detector import detect_domain
        from pipeline.domain.registry import DomainRegistry
        from pipeline.ingestion.profiler import profile_dataframe

        profile = profile_dataframe(sample_df, "sample.csv")
        registry = DomainRegistry(PROJECT_ROOT / "domains")
        result = detect_domain(profile, registry, confidence_threshold=0.1)
        scores = dict(result.all_scores)
        assert "retail_sales" in scores
        assert scores["retail_sales"] >= 0


# ----------------------------------------------------------------------
# 4. Step registry & cleaning steps
# ----------------------------------------------------------------------

class TestSteps:
    def test_all_steps_registered(self):
        # importing runner triggers registration
        import pipeline.core.runner  # noqa: F401
        from pipeline.steps.base import StepRegistry

        expected = [
            "missing_values", "duplicates", "type_conversion",
            "outliers", "datetime_features", "feature_engineering", "scaling",
            "business_rules", "schema_validation", "data_quality_tests", "categorization",
        ]
        for step_type in expected:
            assert step_type in StepRegistry.all(), f"{step_type} not registered"

    def test_missing_values_imputes(self):
        from pipeline.steps.cleaning.missing_values import MissingValuesStep

        df = pd.DataFrame({"a": [1.0, np.nan, 3.0], "b": ["x", None, "z"]})
        out = MissingValuesStep(strategy="impute_median").execute(df)
        assert out["a"].notna().all()

    def test_duplicates_removed(self):
        from pipeline.steps.cleaning.duplicates import DuplicatesStep

        df = pd.DataFrame({"a": [1, 1, 2], "b": [3, 3, 4]})
        out = DuplicatesStep().execute(df)
        assert len(out) == 2

    def test_type_conversion_datetime(self):
        from pipeline.steps.cleaning.type_conversion import TypeConversionStep

        df = pd.DataFrame({"date": ["2024-01-01", "2024-01-02"]})
        out = TypeConversionStep(datetime_columns=["date"]).execute(df)
        assert pd.api.types.is_datetime64_any_dtype(out["date"])

    def test_outliers_flag_column(self):
        from pipeline.steps.preprocessing.outliers import OutlierStep

        df = pd.DataFrame({"v": [1.0, 1.1, 0.9, 1.0, 1.2, 50.0]})
        out = OutlierStep(method="iqr", action="flag").execute(df)
        assert "v_is_outlier" in out.columns
        assert out["v_is_outlier"].sum() >= 1
        # Original column must remain numeric
        assert pd.api.types.is_numeric_dtype(out["v"])

    def test_datetime_features_extracted(self):
        from pipeline.steps.preprocessing.datetime_features import DatetimeFeaturesStep

        df = pd.DataFrame({"date": pd.date_range("2024-01-01", periods=10, freq="D")})
        out = DatetimeFeaturesStep().execute(df)
        assert "date_month" in out.columns
        assert "date_month_sin" in out.columns

    def test_feature_engineering_revenue(self):
        from pipeline.steps.preprocessing.feature_engineering import FeatureEngineeringStep

        df = pd.DataFrame({"quantity": [2, 3], "price": [10.0, 20.0]})
        out = FeatureEngineeringStep(revenue_columns=["quantity", "price"]).execute(df)
        assert "revenue_quantity_price" in out.columns
        assert out["revenue_quantity_price"].iloc[0] == 20.0

    def test_scaling_numeric(self):
        from pipeline.steps.preprocessing.scaling import ScalingStep

        df = pd.DataFrame({"v": [1.0, 2.0, 3.0, 4.0, 5.0]})
        out = ScalingStep(method="standard").execute(df)
        assert abs(out["v"].mean()) < 1e-9

    def test_business_rules_evaluate(self):
        from pipeline.steps.validation.business_rules import BusinessRulesStep

        df = pd.DataFrame({"quantity": [1, 2, -3]})
        rules = [{"column": "quantity", "rule": ">= 0", "severity": "error", "message": "neg"}]
        BusinessRulesStep(rules=rules).execute(df)
        step_metrics = BusinessRulesStep(rules=rules)
        step_metrics.execute(df)
        assert any("1 failures" in m for m in step_metrics.get_metrics()["metrics"])

    def test_data_quality_tests_metrics(self):
        from pipeline.steps.validation.data_quality_tests import DataQualityTestsStep

        df = pd.DataFrame({"a": [1, 2, None], "b": ["x", "x", "y"]})
        step = DataQualityTestsStep()
        step.execute(df)
        results = step.get_metrics()["results"]
        assert any("completeness" in r for r in results)
        assert any("uniqueness" in r for r in results)

    def test_categorization_adds_column(self):
        from pipeline.steps.validation.categorization import CategorizationStep

        df = pd.DataFrame({"desc": ["payment received", "credit note", "unknown thing"]})
        step = CategorizationStep(column="desc")
        out = step.execute(df)
        assert "_category" in out.columns


# ----------------------------------------------------------------------
# 5. State manager
# ----------------------------------------------------------------------

class TestStateManager:
    def test_create_save_load_delete(self, tmp_path):
        from pipeline.core.state import StateManager

        sm = StateManager(tmp_path / "state")
        state = sm.create_state("x.csv", {"k": "v"})
        assert Path(sm.state_dir / f"{state.pipeline_id}.yaml").exists()

        loaded = sm.load(state.pipeline_id)
        assert loaded is not None
        assert loaded.input_file == "x.csv"

        assert sm.list_states()
        assert sm.delete(state.pipeline_id)
        assert sm.load(state.pipeline_id) is None


# ----------------------------------------------------------------------
# 6. Approval manager
# ----------------------------------------------------------------------

class TestApproval:
    def test_auto_approve(self, tmp_path):
        import pipeline.core.runner  # noqa: F401
        from pipeline.core.approval import ApprovalManager
        from pipeline.core.state import StateManager
        from pipeline.steps.base import StepRegistry

        sm = StateManager(tmp_path / "state")
        mgr = ApprovalManager(sm, auto_mode=True)
        plans = [StepRegistry.create_plan("duplicates")]
        approvals = mgr.request_approval(plans)
        assert len(approvals) == 1
        assert approvals[0]["approved"] is True
        assert approvals[0]["mode"] == "auto"


# ----------------------------------------------------------------------
# 7. Pipeline runner (end-to-end)
# ----------------------------------------------------------------------

class TestRunner:
    def test_full_pipeline_retail(self, complex_csv, tmp_project):
        from pipeline.core.runner import PipelineRunner

        runner = PipelineRunner(
            file_path=str(complex_csv),
            domain_override="retail_sales",
            auto_mode=True,
            project_root=tmp_project,
        )
        state = runner.run()

        assert state.current_stage == "completed"
        assert state.domain["name"] == "retail_sales"
        assert len(state.step_results) > 0
        assert all(r["status"] == "completed" for r in state.step_results)

    def test_pipeline_generic_falls_back_to_custom(self, sample_csv, tmp_project):
        from pipeline.core.runner import PipelineRunner

        runner = PipelineRunner(
            file_path=str(sample_csv),
            auto_mode=True,
            project_root=tmp_project,
        )
        state = runner.run()
        # 'generic' detection falls back to custom config; pipeline still completes
        assert state.current_stage == "completed"
        assert len(state.step_plans) > 0

    def test_rejected_step_skipped(self, complex_csv, tmp_project):
        from pipeline.core.approval import ApprovalManager
        from pipeline.core.runner import PipelineRunner

        # Monkey-patch approval to reject everything
        original = ApprovalManager.request_approval

        def reject_all(self, step_plans):
            self.approvals = [
                {"step_plan_name": p.name, "approved": False, "mode": "test"}
                for p in step_plans
            ]
            return self.approvals

        ApprovalManager.request_approval = reject_all
        try:
            runner = PipelineRunner(
                file_path=str(complex_csv),
                domain_override="retail_sales",
                auto_mode=True,
                project_root=tmp_project,
            )
            state = runner.run()
            assert state.current_stage == "completed"
            assert len(state.step_results) == 0  # nothing executed
        finally:
            ApprovalManager.request_approval = original


# ----------------------------------------------------------------------
# 8. Exporter & reports
# ----------------------------------------------------------------------

class TestOutput:
    def test_kpis_from_raw_data(self, sample_df):
        from pipeline.output.exporter import compute_kpis

        kpis = compute_kpis(sample_df, "retail_sales")
        assert kpis["row_count"] == 5
        assert "total_revenue" in kpis
        assert kpis["total_revenue"] > 0
        assert kpis["unique_stores"] == 2

    def test_exporter_writes_outputs(self, sample_df, tmp_path):
        from pipeline.output.exporter import DataExporter

        class Cfg:
            formats = ["parquet", "csv"]
            dashboard_dir = "exports/dashboard"
            frontend_dir = "exports/frontend"
            report_dir = "exports/reports"

        exporter = DataExporter(tmp_path, Cfg())
        result = exporter.export(
            pipeline_id="test123",
            df=sample_df,
            domain_name="retail_sales",
            domain_layout={"kpis": ["total_revenue"], "charts": []},
            profile={"quality_score": 100.0},
            input_file="sample.csv",
            raw_df=sample_df,
        )
        assert len(result["written"]) >= 4
        assert not result["errors"]
        assert (tmp_path / "exports/dashboard/test123.parquet").exists()
        assert (tmp_path / "exports/frontend/test123.json").exists()

    def test_report_generator_html_and_md(self, tmp_path):
        from pipeline.output.report_generator import ReportGenerator

        class Cfg:
            report_dir = "exports/reports"

        reporter = ReportGenerator(tmp_path, "exports/reports")
        context = reporter.build_context(
            pipeline_id="test123",
            input_file="sample.csv",
            status="completed",
            domain={"name": "retail_sales", "confidence": 0.9},
            profile={"quality_score": 95.0, "rows": 5, "columns": 5, "quality_issues": []},
            step_results=[
                {
                    "step_type": "duplicates",
                    "status": "completed",
                    "input_shape": [5, 5],
                    "output_shape": [5, 5],
                    "message": "ok",
                    "error": None,
                }
            ],
            kpis={"total_revenue": 100.0},
            preview_df=pd.DataFrame({"a": [1]}),
        )
        html_path = reporter.generate_html(context)
        md_path = reporter.generate_markdown(context)

        html = Path(html_path).read_text()
        md = Path(md_path).read_text()
        assert "retail_sales" in html
        assert "total_revenue" in html or "total revenue" in html
        assert "duplicates" in html
        assert "retail_sales" in md


# ----------------------------------------------------------------------
# 9. CLI
# ----------------------------------------------------------------------

class TestCLI:
    def test_version_without_csv(self):
        """--version must work without requiring a CSV input file."""
        from typer.testing import CliRunner

        from pipeline.cli import app

        runner = CliRunner()
        result = runner.invoke(app, ["--version"])
        assert result.exit_code == 0, f"Expected exit 0, got {result.exit_code}: {result.output}"
        assert "DataForge" in result.output
        assert "v1.0.0" in result.output
