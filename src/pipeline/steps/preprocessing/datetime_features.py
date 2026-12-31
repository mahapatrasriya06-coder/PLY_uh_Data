"""
Datetime Features Step — Extract 15+ features from datetime columns
"""
from typing import Any

import numpy as np
import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("datetime_features")
class DatetimeFeaturesStep(BaseStep):
    step_type = "datetime_features"
    description = "Extract cyclical and calendar features from datetime columns"

    def __init__(
        self,
        datetime_columns: list[str] | None = None,
        features: list[str] | None = None,
    ):
        super().__init__(
            datetime_columns=datetime_columns,
            features=features
        )

    DEFAULT_FEATURES = [
        "year", "month", "day", "day_of_week", "quarter",
        "hour", "minute", "second",
        "year_sin", "year_cos", "month_sin", "month_cos",
        "day_sin", "day_cos", "weekofyear",
    ]

    def _cyclical(self, val, max_val) -> tuple:
        """Convert value to sin/cos representation for cyclical features (NaN-safe)."""
        with np.errstate(invalid="ignore", divide="ignore"):
            rad = 2 * np.pi * (val / max_val) if max_val else val * 0
            return np.sin(rad), np.cos(rad)

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        target_cols = self.params["datetime_columns"] or [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])]
        features = self.params["features"] or self.DEFAULT_FEATURES

        actions = []

        for col in target_cols:
            if col not in df.columns:
                continue
            dt = df[col]

            # Extract basic temporal features
            df[f"{col}_year"] = dt.dt.year
            df[f"{col}_month"] = dt.dt.month
            df[f"{col}_day"] = dt.dt.day
            df[f"{col}_day_of_week"] = dt.dt.day_of_week
            df[f"{col}_quarter"] = dt.dt.quarter

            # Cyclical transformations
            df[f"{col}_year_sin"], df[f"{col}_year_cos"] = self._cyclical(
                df[f"{col}_year"].astype(float),
                df[f"{col}_year"].max() - df[f"{col}_year"].min()
            )
            df[f"{col}_month_sin"], df[f"{col}_month_cos"] = self._cyclical(
                df[f"{col}_month"].astype(float), 12
            )
            df[f"{col}_day_sin"], df[f"{col}_day_cos"] = self._cyclical(
                df[f"{col}_day"].astype(float),
                df[f"{col}_day"].max() - df[f"{col}_day"].min()
            )

            # Additional features
            if "hour" in features:
                df[f"{col}_hour"] = dt.dt.hour
            if "minute" in features:
                df[f"{col}_minute"] = dt.dt.minute
            if "second" in features:
                df[f"{col}_second"] = dt.dt.second
            if "quarter" in features:
                df[f"{col}_quarter"] = dt.dt.quarter
            if "day_of_week" in features:
                df[f"{col}_day_of_week"] = dt.dt.day_of_week
            if "weekofyear" in features:
                df[f"{col}_weekofyear"] = dt.dt.isocalendar().week.astype(float)

            n_features = len([f for f in features if f in df.columns])
            actions.append(f"extracted {n_features} datetime features from {col}")

        self._last_actions = actions
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"actions": getattr(self, '_last_actions', [])}
