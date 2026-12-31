"""
Missing Values Step — Drop or impute missing data
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("missing_values")
class MissingValuesStep(BaseStep):
    step_type = "missing_values"
    description = "Handle missing values: drop columns/rows or impute"

    def __init__(
        self,
        strategy: str = "auto",  # auto, drop_column, drop_row, impute_median, impute_mode, impute_constant
        threshold_drop: float = 0.9,      # Drop column if null_pct > this
        threshold_impute: float = 0.5,    # Impute if null_pct > this (and <= threshold_drop)
        constant_value: Any = None,
        columns: list[str] | None = None,
    ):
        super().__init__(
            strategy=strategy,
            threshold_drop=threshold_drop,
            threshold_impute=threshold_impute,
            constant_value=constant_value,
            columns=columns
        )

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        target_cols = self.params["columns"] or df.columns.tolist()
        strategy = self.params["strategy"]

        actions = []

        for col in target_cols:
            if col not in df.columns:
                continue
            null_pct = df[col].isna().mean()

            if null_pct == 0:
                continue

            if strategy == "auto":
                if null_pct > self.params["threshold_drop"]:
                    action = "drop_column"
                elif null_pct > self.params["threshold_impute"]:
                    action = "impute_median" if pd.api.types.is_numeric_dtype(df[col]) else "impute_mode"
                else:
                    action = "impute_median" if pd.api.types.is_numeric_dtype(df[col]) else "impute_mode"
            else:
                action = strategy

            if action == "drop_column":
                df = df.drop(columns=[col])
                actions.append(f"dropped {col} ({null_pct:.1%} null)")
            elif action == "drop_row":
                before = len(df)
                df = df.dropna(subset=[col])
                actions.append(f"dropped {before - len(df)} rows from {col}")
            elif action == "impute_median" and pd.api.types.is_numeric_dtype(df[col]):
                val = df[col].median()
                df[col] = df[col].fillna(val)
                actions.append(f"imputed {col} with median={val}")
            elif action == "impute_mode":
                val = df[col].mode().iloc[0] if not df[col].mode().empty else ""
                df[col] = df[col].fillna(val)
                actions.append(f"imputed {col} with mode={val}")
            elif action == "impute_constant":
                val = self.params["constant_value"]
                df[col] = df[col].fillna(val)
                actions.append(f"imputed {col} with constant={val}")

        self._last_actions = actions
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"actions": getattr(self, '_last_actions', [])}
