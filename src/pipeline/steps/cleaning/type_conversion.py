"""
Type Conversion Step — Parse datetime, coerce numeric, categorize
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("type_conversion")
class TypeConversionStep(BaseStep):
    step_type = "type_conversion"
    description = "Convert column types: datetime, numeric, category"

    def __init__(
        self,
        datetime_columns: list[str] | None = None,
        numeric_columns: list[str] | None = None,
        categorical_columns: list[str] | None = None,
        datetime_format: str | None = None,  # None = infer
        errors: str = "coerce",  # raise, coerce, ignore
    ):
        super().__init__(
            datetime_columns=datetime_columns,
            numeric_columns=numeric_columns,
            categorical_columns=categorical_columns,
            datetime_format=datetime_format,
            errors=errors
        )

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        actions = []

        # Datetime conversion
        for col in self.params["datetime_columns"] or []:
            if col in df.columns:
                try:
                    df[col] = pd.to_datetime(df[col], format=self.params["datetime_format"], errors=self.params["errors"])
                    actions.append(f"converted {col} to datetime")
                except Exception as e:
                    actions.append(f"failed {col} to datetime: {e}")

        # Numeric conversion
        for col in self.params["numeric_columns"] or []:
            if col in df.columns:
                try:
                    df[col] = pd.to_numeric(df[col], errors=self.params["errors"])
                    actions.append(f"converted {col} to numeric")
                except Exception as e:
                    actions.append(f"failed {col} to numeric: {e}")

        # Categorical conversion
        for col in self.params["categorical_columns"] or []:
            if col in df.columns:
                df[col] = df[col].astype("category")
                actions.append(f"converted {col} to category")

        self._actions = actions
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"actions": getattr(self, '_actions', [])}
