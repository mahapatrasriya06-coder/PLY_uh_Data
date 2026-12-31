"""
Scaling Step — Robust/Standard/MinMax/Quantile normalization
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("scaling")
class ScalingStep(BaseStep):
    step_type = "scaling"
    description = "Scale numeric columns using specified method"

    def __init__(
        self,
        method: str = "robust",  # robust, standard, minmax, quantile
        columns: list[str] | None = None,
    ):
        super().__init__(
            method=method,
            columns=columns
        )

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        target_cols = self.params["columns"] or [c for c in df.columns if df[c].dtype in ["int64", "float64"]]
        method = self.params["method"]

        actions = []

        for col in target_cols:
            if col not in df.columns:
                continue
            s = df[col].dropna()

            if method == "robust":
                median = s.median()
                iqr = s.quantile(0.75) - s.quantile(0.25)
                df[col] = (df[col] - median) / iqr if iqr != 0 else df[col]
            elif method == "standard":
                mean = s.mean()
                std = s.std()
                df[col] = (df[col] - mean) / std if std != 0 else df[col]
            elif method == "minmax":
                min_val = s.min()
                max_val = s.max()
                df[col] = (df[col] - min_val) / (max_val - min_val) if max_val != min_val else df[col]
            elif method == "quantile":
                q1 = s.quantile(0.25)
                q3 = s.quantile(0.75)
                df[col] = (df[col] - q1) / (q3 - q1) if q3 != q1 else df[col]

            actions.append(f"scaled {col} using {method}")

        self._last_actions = actions
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"actions": getattr(self, '_last_actions', [])}
