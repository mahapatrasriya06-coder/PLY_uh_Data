"""
Data Quality Tests Step — Completeness, uniqueness, freshness, distribution
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("data_quality_tests")
class DataQualityTestsStep(BaseStep):
    step_type = "data_quality_tests"
    description = "Run comprehensive data quality tests"

    def __init__(
        self,
        test_types: list[str] | None = None,
    ):
        super().__init__(test_types=test_types)

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        test_types = self.params["test_types"] or ["completeness", "uniqueness", "freshness", "distribution"]
        results = []

        # Completeness: percentage of non-null values per column
        if "completeness" in test_types:
            null_pcts = df.isna().mean() * 100
            for col in df.columns:
                results.append(f"completeness {col}: {null_pcts[col]:.1f}% null")

        # Uniqueness: percentage of unique values per column
        if "uniqueness" in test_types:
            unique_pcts = df.nunique() / len(df) * 100 if len(df) > 0 else df.nunique() * 0
            for col in df.columns:
                results.append(f"uniqueness {col}: {unique_pcts[col]:.1f}% unique")

        # Freshness: for datetime columns, check recency
        if "freshness" in test_types:
            date_cols = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
            for col in date_cols:
                latest = df[col].max()
                results.append(f"freshness {col}: latest date {latest}")

        # Distribution: for numeric columns, check skew/kurtosis
        if "distribution" in test_types:
            num_cols = df.select_dtypes(include=["int64", "float64"]).columns
            for col in num_cols:
                s = df[col].dropna()
                if len(s) > 0:
                    skew = float(s.skew())
                    kurt = float(s.kurtosis())
                    results.append(f"distribution {col}: skew={skew:.2f}, kurtosis={kurt:.2f}")

        self._last_results = results
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"results": getattr(self, '_last_results', [])}
