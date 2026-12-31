"""
Business Rules Step — YAML-driven validation rules
"""
import datetime
from typing import Any

import pandas as pd

from pipeline.steps.base import BaseStep, StepRegistry


@StepRegistry.register("business_rules")
class BusinessRulesStep(BaseStep):
    step_type = "business_rules"
    description = "Apply YAML-driven business rules to data"

    def __init__(
        self,
        rules: list[dict[str, Any]] | None = None,
    ):
        super().__init__(rules=rules)

    DEFAULT_RULES = [
        {"column": "quantity", "rule": ">= 0", "severity": "error", "message": "Negative quantity indicates return"},
        {"column": "amount", "rule": "!= 0", "severity": "warning", "message": "Zero-amount transactions may be errors"},
        {"column": "value", "rule": "not_null", "severity": "error", "message": "Sensor readings cannot be null"},
        {"column": "date", "rule": "not_future", "severity": "warning", "message": "Date should not be in the future"},
    ]

    def _evaluate_rule(self, rule: dict[str, Any], series: pd.Series) -> tuple:
        col = rule["column"]
        rule_str = rule["rule"]
        message = rule.get("message", "")

        vals = series.dropna()

        compliant = True
        failed_count = 0

        if ">=" in rule_str and "0" in rule_str:
            compliant = (vals >= 0).all()
            failed_count = int((vals < 0).sum())
        elif "!=" in rule_str and "0" in rule_str:
            compliant = (vals != 0).all()
            failed_count = int((vals == 0).sum())
        elif "not_null" in rule_str or "not null" in rule_str:
            compliant = vals.notna().all()
            failed_count = int(vals.isna().sum())
        elif "not_future" in rule_str:
            now = datetime.datetime.now()
            # Try to parse dates in the column
            if pd.api.types.is_datetime64_any_dtype(vals):
                future_count = (vals > pd.Timestamp(now)).sum()
                compliant = future_count == 0
                failed_count = future_count
            else:
                compliant = True
                failed_count = 0
        else:
            compliant = True
            failed_count = 0

        return compliant, failed_count, f"Rule [{rule_str}] on {col}: {message} ({failed_count} failures)"

    def execute(self, df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        rules = self.params["rules"] or self.DEFAULT_RULES
        metrics = []

        for rule in rules:
            col = rule["column"]
            if col not in df.columns:
                metrics.append(f"skipped rule for {col}: column not found")
                continue
            series = df[col]
            compliant, failed_count, msg = self._evaluate_rule(rule, series)
            metrics.append(msg)

        self._last_metrics = metrics
        return df

    def get_metrics(self) -> dict[str, Any]:
        return {"metrics": getattr(self, '_last_metrics', [])}
