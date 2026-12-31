"""
Feature Engineering Step — Create derived features (revenue, rolling stats, lags, interactions)
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("feature_engineering")
class FeatureEngineeringStep(BaseStep):
    step_type = "feature_engineering"
    description = "Create derived features for tabular data"

    def __init__(
        self,
        revenue_columns: list[str] | None = None,
        rolling_windows: list[int] | None = None,
        lag_columns: list[str] | None = None,
        lag_steps: list[int] | None = None,
    ):
        super().__init__(
            revenue_columns=revenue_columns,
            rolling_windows=rolling_windows,
            lag_columns=lag_columns,
            lag_steps=lag_steps
        )

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        actions = []

        # Revenue feature: quantity * price
        revenue_cols = self.params["revenue_columns"]
        if revenue_cols:
            rev_cols = [c for c in revenue_cols if c in df.columns]
            if len(rev_cols) >= 2:
                q_col = rev_cols[0]
                p_col = rev_cols[1]
                if q_col in df.columns and p_col in df.columns:
                    df[f"revenue_{q_col}_{p_col}"] = df[q_col] * df[p_col]
                    actions.append(f"created revenue column: {q_col} * {p_col}")

        # Rolling statistics
        rolling_windows = self.params["rolling_windows"]
        if rolling_windows:
            for col in df.columns:
                if df[col].dtype in ["int64", "float64"]:
                    for window in rolling_windows:
                        df[f"{col}_rolling_mean_{window}"] = df[col].rolling(window=window, min_periods=1).mean()
                        df[f"{col}_rolling_std_{window}"] = df[col].rolling(window=window, min_periods=1).std()
            actions.append(f"added rolling statistics with windows {rolling_windows}")

        # Lag features
        lag_columns = self.params["lag_columns"]
        lag_steps = self.params["lag_steps"] or [1]
        if lag_columns:
            for col in lag_columns:
                if col in df.columns and pd.api.types.is_numeric_dtype(df[col]):
                    for step in lag_steps:
                        df[f"{col}_lag_{step}"] = df[col].shift(step)
            actions.append(f"added lag features for {lag_columns} with steps {lag_steps}")

        # Interaction features (numeric columns)
        num_cols = df.select_dtypes(include=["int64", "float64"]).columns.tolist()
        if len(num_cols) >= 2:
            for i, c1 in enumerate(num_cols):
                for c2 in num_cols[i+1:]:
                    df[f"interaction_{c1}_{c2}"] = df[c1] * df[c2]
            actions.append("added interaction features for all numeric column pairs")

        self._last_actions = actions
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"actions": getattr(self, '_last_actions', [])}
