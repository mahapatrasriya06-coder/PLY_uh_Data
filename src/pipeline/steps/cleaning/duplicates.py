"""
Duplicates Step — Exact or subset-key deduplication
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("duplicates")
class DuplicatesStep(BaseStep):
    step_type = "duplicates"
    description = "Remove duplicate rows (exact or by subset)"

    def __init__(
        self,
        subset: list[str] | None = None,  # Columns to consider; None = all columns
        keep: str = "first",  # first, last, False (drop all duplicates)
    ):
        super().__init__(subset=subset, keep=keep)

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        before = len(df)
        subset = self.params["subset"]
        keep = self.params["keep"]

        if subset:
            # Validate subset columns exist
            missing = [c for c in subset if c not in df.columns]
            if missing:
                raise ValueError(f"Subset columns not found: {missing}")
            df = df.drop_duplicates(subset=subset, keep=keep)
        else:
            df = df.drop_duplicates(keep=keep)

        removed = before - len(df)
        self._removed = removed
        self._subset = subset
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {
            "rows_removed": getattr(self, '_removed', 0),
            "subset": getattr(self, '_subset', None)
        }
