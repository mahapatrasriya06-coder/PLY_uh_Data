"""
Categorization Step — Keyword-based category assignment (financial domain)
"""
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("categorization")
class CategorizationStep(BaseStep):
    step_type = "categorization"
    description = "Assign categories based on keyword matching"

    def __init__(
        self,
        column: str,
        categories: dict[str, list[str]] | None = None,
    ):
        super().__init__(column=column, categories=categories)

    DEFAULT_CATEGORIES = {
        "financial": ["debit", "credit", "expense", "revenue", "income"],
        "transaction_type": ["payment", "receipt", "transfer", "deposit"],
    }

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        column = self.params["column"]
        categories = self.params["categories"] or self.DEFAULT_CATEGORIES

        if column not in df.columns:
            self._last_action = f"skipped: column {column} not found"
            return df

        # Initialize category column
        df["_category"] = "other"

        actions = []

        for cat_name, keywords in categories.items():
            # Match if any keyword appears in the column value (case-insensitive)
            mask = df[column].astype(str).str.lower().str.contains("|".join(keywords), na=False)
            df.loc[mask & (df["_category"] == "other"), "_category"] = cat_name

        n_cats = len(set(df["_category"])) - 1  # subtract "other"
        actions.append(f"categorized column {column} into {n_cats} categories")

        # Keep the category column
        df["_category"] = df["_category"]  # ensure it's kept

        self._last_action = f"categorized {column} into {n_cats} categories"
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"action": getattr(self, '_last_action', [])}
