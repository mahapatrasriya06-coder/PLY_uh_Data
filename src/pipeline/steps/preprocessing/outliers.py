"""
Outlier Step — IQR/Z-score detection, capping, removal, or flagging
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("outliers")
class OutlierStep(BaseStep):
    step_type = "outliers"
    description = "Detect and handle outliers using IQR or Z-score method"

    def __init__(
        self,
        method: str = "iqr",  # iqr or zscore
        threshold: float = 1.5,  # IQR multiplier or Z-score threshold
        action: str = "flag",  # flag, cap, remove
        columns: list[str] | None = None,
    ):
        super().__init__(
            method=method,
            threshold=threshold,
            action=action,
            columns=columns
        )

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        target_cols = self.params["columns"] or [c for c in df.columns if df[c].dtype in ["int64", "float64"]]
        method = self.params["method"]
        threshold = self.params["threshold"]
        action = self.params["action"]

        actions = []

        for col in target_cols:
            if col not in df.columns:
                continue
            s = df[col].dropna()
            if len(s) < 4:
                continue

            if method == "iqr":
                q1 = s.quantile(0.25)
                q3 = s.quantile(0.75)
                iqr = q3 - q1
                lower = q1 - threshold * iqr
                upper = q3 + threshold * iqr
            else:  # zscore
                lower = -threshold
                upper = threshold

            mask = (s < lower) | (s > upper)
            outlier_count = mask.sum()

            if action == "flag":
                # Add a boolean flag column instead of corrupting the numeric column
                df[f"{col}_is_outlier"] = mask.reindex(df.index, fill_value=False).astype(bool)
                actions.append(f"flagged {outlier_count} outliers in {col} (added {col}_is_outlier)")
            elif action == "cap":
                df[col] = df[col].clip(lower=lower, upper=upper)
                actions.append(f"capped {outlier_count} outliers in {col} to [{lower}, {upper}]")
            elif action == "remove":
                before = len(df)
                df = df[~mask]
                actions.append(f"removed {before - len(df)} rows with outliers in {col}")

        self._last_actions = actions
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"actions": getattr(self, '_last_actions', [])}
