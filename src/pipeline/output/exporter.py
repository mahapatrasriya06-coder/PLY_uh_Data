"""
DataExporter — Dashboard Parquet outputs + frontend JSON metadata

Produces:
  exports/dashboard/
    {pipeline_id}.parquet              — wide (final cleaned dataset)
    {pipeline_id}_tidy.parquet         — tidy long format (date × column × value)
    {pipeline_id}_kpis.parquet         — KPI summary (wide entity×metrics)
    {pipeline_id}_partitioned/         — date-partitioned dataset (if date column exists)

  exports/frontend/
    {pipeline_id}.json                 — metadata, KPIs, timeseries, filters,
                                        entities, chart configs
"""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from pipeline.core.logger import get_logger

logger = get_logger(__name__)


# ----------------------------------------------------------------------
# KPI computation — domain-aware with generic fallbacks
# ----------------------------------------------------------------------

def _find_column(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Find first column whose name contains any candidate keyword."""
    for cand in candidates:
        for col in df.columns:
            if cand in str(col).lower():
                return col
    return None


def _is_numeric(series: pd.Series) -> bool:
    return pd.api.types.is_numeric_dtype(series)


def compute_kpis(df: pd.DataFrame, domain_name: str) -> dict[str, Any]:
    """Compute domain-aware KPIs with graceful fallbacks.

    Returns a flat dict of KPI name → value (JSON-safe).
    """
    kpis: dict[str, Any] = {}
    if df is None or len(df) == 0:
        return {"row_count": 0}

    # --- Common KPIs ---
    kpis["row_count"] = int(len(df))
    kpis["column_count"] = int(len(df.columns))

    # --- Revenue-style KPIs (retail) ---
    revenue_col = _find_column(df, ["revenue"])
    if revenue_col is None:
        qty_col = _find_column(df, ["quantity", "qty", "units"])
        price_col = _find_column(df, ["price", "cost", "amount"])
        if qty_col and price_col and _is_numeric(df[qty_col]) and _is_numeric(df[price_col]):
            kpis["total_revenue"] = round(float((df[qty_col] * df[price_col]).sum()), 2)
            revenue_col = None  # computed inline

    if "total_revenue" not in kpis and revenue_col and _is_numeric(df.get(revenue_col, pd.Series(dtype=float))):
        kpis["total_revenue"] = round(float(df[revenue_col].sum()), 2)

    if "total_revenue" in kpis:
        kpis["total_orders"] = int(len(df))
        kpis["avg_order_value"] = round(kpis["total_revenue"] / max(kpis["total_orders"], 1), 2)

    # Units sold
    units_col = _find_column(df, ["quantity", "qty", "units"])
    if units_col and _is_numeric(df[units_col]):
        kpis["total_units_sold"] = round(float(df[units_col].sum()), 2)

    # --- Financial KPIs ---
    amount_col = _find_column(df, ["amount", "spend"])
    if amount_col and _is_numeric(df[amount_col]):
        kpis["total_spend"] = round(float(df[amount_col].sum()), 2)
        kpis["avg_transaction"] = round(float(df[amount_col].mean()), 2)
        kpis["transaction_count"] = int(len(df))
        # Net flow: sum of debits minus credits if sign-based
        if (df[amount_col] < 0).any() and (df[amount_col] > 0).any():
            kpis["net_flow"] = round(float(df[amount_col].sum()), 2)

    # --- IoT KPIs ---
    value_col = _find_column(df, ["value", "reading", "measurement", "temperature", "humidity", "pressure"])
    if value_col and _is_numeric(df[value_col]):
        kpis["avg_reading"] = round(float(df[value_col].mean()), 4)
        kpis["min_reading"] = round(float(df[value_col].min()), 4)
        kpis["max_reading"] = round(float(df[value_col].max()), 4)
        completeness = float(df.notna().mean().mean() * 100)
        kpis["data_completeness"] = round(completeness, 2)

    # Sensor count
    sensor_col = _find_column(df, ["sensor", "device"])
    if sensor_col:
        kpis["sensor_count"] = int(df[sensor_col].nunique())

    # --- Anomaly / outlier counts (from flag columns added by outliers step) ---
    flag_cols = [c for c in df.columns if str(c).endswith("_is_outlier")]
    if flag_cols:
        kpis["anomaly_count"] = int(sum(bool(df[c].fillna(False).sum()) for c in flag_cols))

    # --- Unique entity KPIs ---
    for keyword, kpi_name in [
        ("customer", "unique_customers"),
        ("store", "unique_stores"),
        ("product", "unique_products"),
        ("category", "unique_categories"),
    ]:
        col = _find_column(df, [keyword])
        if col:
            kpis[kpi_name] = int(df[col].nunique())

    # --- Data quality KPIs ---
    kpis["duplicate_rows"] = int(df.duplicated().sum())
    kpis["null_percentage"] = round(float(df.isna().mean().mean() * 100), 2)

    return kpis


def build_timeseries(df: pd.DataFrame, date_col: str, max_points: int = 500) -> list[dict[str, Any]]:
    """Aggregate numeric columns by date for timeseries charts."""
    if df is None or date_col not in df.columns or len(df) == 0:
        return []

    work = df.copy()
    try:
        work[date_col] = pd.to_datetime(work[date_col], errors="coerce")
    except Exception:
        return []
    work = work.dropna(subset=[date_col])
    if work.empty:
        return []

    numeric_cols = [
        c for c in work.select_dtypes(include=[np.number]).columns
        if not str(c).endswith("_is_outlier")
    ][:8]  # limit series count

    grouped = work.groupby(work[date_col].dt.date)[numeric_cols].mean() if numeric_cols else None
    if grouped is None:
        grouped = work.groupby(work[date_col].dt.date).size().to_frame("count")
        grouped = grouped.reset_index()
        grouped.columns = [date_col, "count"]
        return [
            {"date": str(row[date_col]), "metric": "count", "value": float(row["count"])}
            for _, row in grouped.iterrows()
        ]

    grouped = grouped.reset_index()
    long = grouped.melt(id_vars=date_col, var_name="metric", value_name="value")

    points = []
    for _, row in long.iterrows():
        v = row["value"]
        if pd.isna(v):
            continue
        points.append({"date": str(row[date_col]), "metric": str(row["metric"]), "value": round(float(v), 4)})
        if len(points) >= max_points:
            break
    return points


def build_filters(df: pd.DataFrame) -> dict[str, list[Any]]:
    """Unique values of low-cardinality categorical columns → filter options.

    Only includes string/category-like columns (skips numeric, derived, flag columns)
    so frontend filters are meaningful.
    """
    filters: dict[str, list[Any]] = {}
    if df is None or len(df) == 0:
        return filters

    for col in df.columns:
        name = str(col)
        # Skip flag and engineered columns
        if name.endswith("_is_outlier"):
            continue
        if any(name.startswith(prefix) or f"_{prefix}" in name for prefix in ("interaction_", "date_", "revenue_")):
            continue
        # Only categorical/string-like columns
        if not isinstance(df[col].dtype, pd.CategoricalDtype) and pd.api.types.is_numeric_dtype(df[col]):
            continue
        nunique = df[col].nunique()
        if 2 <= nunique <= 50:
            values = df[col].dropna().unique()
            try:
                filters[name] = [str(v) for v in sorted(values, key=str)]
            except Exception:
                filters[name] = [str(v) for v in values[:50]]
    return filters


def build_entities(df: pd.DataFrame) -> dict[str, list[str]]:
    """Unique values of ID-like columns → entity lists for frontend."""
    entities: dict[str, list[str]] = {}
    if df is None or len(df) == 0:
        return entities

    for col in df.columns:
        name = str(col).lower()
        if any(kw in name for kw in ("_id", "id_", "customer", "store", "product", "sensor", "device", "account", "merchant")):
            nunique = df[col].nunique()
            if nunique <= 1000:
                entities[str(col)] = [str(v) for v in sorted(df[col].dropna().unique(), key=str)[:200]]
    return entities


def _resolve_column(requested: str | None, df: pd.DataFrame) -> str | None:
    """Resolve a requested column name to an actual column (exact → fuzzy alias)."""
    if not requested:
        return None
    if requested in df.columns:
        return requested
    # Fuzzy: first column containing the requested keyword
    for col in df.columns:
        if requested.lower() in str(col).lower():
            return str(col)
    return None


def build_chart_configs(domain_layout: dict | None, df: pd.DataFrame, date_col: str | None) -> list[dict[str, Any]]:
    """Convert domain dashboard_layout charts into frontend chart configs.

    Resolves x/y/group_by against actual columns (exact match first, then fuzzy alias).
    """
    charts = []
    if not domain_layout or not isinstance(domain_layout.get("charts"), list):
        return charts

    for chart in domain_layout["charts"]:
        if not isinstance(chart, dict):
            continue

        x = _resolve_column(chart.get("x"), df)
        y = _resolve_column(chart.get("y"), df)
        group_by = _resolve_column(chart.get("group_by"), df)

        cfg = {
            "type": chart.get("type", "line"),
            "x": x,
            "y": y,
            "group_by": group_by,
            "requested": {"x": chart.get("x"), "y": chart.get("y"), "group_by": chart.get("group_by")},
        }
        cfg["available"] = x is not None and y is not None
        charts.append(cfg)

    return charts


# ----------------------------------------------------------------------
# Main exporter
# ----------------------------------------------------------------------

class DataExporter:
    """Export dashboard Parquet files + frontend JSON from pipeline results."""

    def __init__(self, project_root: Path, output_config):
        self.project_root = Path(project_root)
        self.output_config = output_config
        self.dashboard_dir = self.project_root / output_config.dashboard_dir
        self.frontend_dir = self.project_root / output_config.frontend_dir
        self.report_dir = self.project_root / output_config.report_dir
        for d in (self.dashboard_dir, self.frontend_dir, self.report_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------

    def export(
        self,
        pipeline_id: str,
        df: pd.DataFrame | None,
        domain_name: str | None,
        domain_layout: dict | None = None,
        profile: dict | None = None,
        input_file: str = "",
        raw_df: pd.DataFrame | None = None,
    ) -> dict[str, Any]:
        """Run all exports. Returns {'written': [paths], 'kpis': {...}, 'errors': [...]}."""
        written: list[str] = []
        errors: list[str] = []

        # KPIs are computed from the ORIGINAL data (pre-transformation) so that
        # business metrics (revenue, spend, averages) reflect real values,
        # not post-scaling artifacts. Falls back to final df if raw unavailable.
        kpi_source = raw_df if raw_df is not None and len(raw_df) > 0 else df
        kpis = compute_kpis(kpi_source, domain_name or "generic")

        date_col = self._detect_date_column(df)

        # --- Parquet outputs (if configured) ---
        if "parquet" in self.output_config.formats:
            written.extend(self._export_parquet(pipeline_id, df, date_col, kpis, errors))

        # --- CSV copy ---
        if "csv" in self.output_config.formats:
            path = self._export_csv(pipeline_id, df, errors)
            if path:
                written.append(path)

        # --- Frontend JSON ---
        json_path = self._export_frontend_json(
            pipeline_id, df, domain_name, domain_layout, profile, input_file, kpis, date_col, errors
        )
        if json_path:
            written.append(json_path)

        logger.info(f"Exporter wrote {len(written)} files ({len(errors)} errors)")
        return {"written": written, "kpis": kpis, "errors": errors, "date_col": date_col}

    # ------------------------------------------------------------------

    @staticmethod
    def _detect_date_column(df: pd.DataFrame | None) -> str | None:
        if df is None:
            return None
        for col in df.columns:
            name = str(col).lower()
            if "date" in name or "time" in name or "timestamp" in name:
                return col
        # Fallback: any datetime-dtype column
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                return str(col)
        return None

    def _export_parquet(self, pipeline_id: str, df, date_col, kpis, errors) -> list[str]:
        written = []
        if df is None or len(df) == 0:
            return written

        try:
            # Wide
            wide_path = self.dashboard_dir / f"{pipeline_id}.parquet"
            df.to_parquet(wide_path, index=False)
            written.append(str(wide_path))
        except Exception as e:
            errors.append(f"wide parquet: {e}")
            return written

        try:
            # Tidy long
            tidy = df.melt(id_vars=[date_col] if date_col else [], var_name="column", value_name="value")
            tidy["value"] = tidy["value"].astype(str)
            tidy_path = self.dashboard_dir / f"{pipeline_id}_tidy.parquet"
            tidy.to_parquet(tidy_path, index=False)
            written.append(str(tidy_path))
        except Exception as e:
            errors.append(f"tidy parquet: {e}")

        try:
            # KPI summary as single-row wide parquet (entity×metrics style)
            kpi_df = pd.DataFrame([kpis])
            kpi_path = self.dashboard_dir / f"{pipeline_id}_kpis.parquet"
            kpi_df.to_parquet(kpi_path, index=False)
            written.append(str(kpi_path))
        except Exception as e:
            errors.append(f"kpis parquet: {e}")

        try:
            # Date-partitioned dataset
            if date_col:
                part_df = df.copy()
                try:
                    part_df[date_col] = pd.to_datetime(part_df[date_col], errors="coerce")
                    part_df = part_df.dropna(subset=[date_col])
                    if not part_df.empty:
                        part_dir = self.dashboard_dir / f"{pipeline_id}_partitioned"
                        part_df.to_parquet(part_dir, index=False, partition_cols=[date_col])
                        written.append(str(part_dir))
                except Exception as e:
                    errors.append(f"partitioned parquet: {e}")
        except Exception:
            pass

        return written

    def _export_csv(self, pipeline_id: str, df, errors) -> str | None:
        if df is None or len(df) == 0:
            return None
        try:
            csv_path = self.dashboard_dir / f"{pipeline_id}.csv"
            df.to_csv(csv_path, index=False)
            return str(csv_path)
        except Exception as e:
            errors.append(f"csv: {e}")
            return None

    def _export_frontend_json(
        self,
        pipeline_id: str,
        df,
        domain_name,
        domain_layout,
        profile,
        input_file,
        kpis,
        date_col,
        errors,
    ) -> str | None:
        try:
            # Schema info
            schema = []
            if df is not None:
                for col in df.columns:
                    schema.append({"name": str(col), "dtype": str(df[col].dtype)})

            payload = {
                "metadata": {
                    "pipeline_id": pipeline_id,
                    "input_file": input_file,
                    "domain": domain_name,
                    "generated_by": "dataforge",
                    "quality_score": (profile or {}).get("quality_score"),
                    "rows": len(df) if df is not None else 0,
                    "columns": len(df.columns) if df is not None else 0,
                },
                "schema": schema,
                "kpis": kpis,
                "timeseries": build_timeseries(df, date_col) if date_col else [],
                "filters": build_filters(df),
                "entities": build_entities(df),
                "charts": build_chart_configs(domain_layout, df if df is not None else pd.DataFrame(), date_col),
            }

            json_path = self.frontend_dir / f"{pipeline_id}.json"
            with open(json_path, "w") as f:
                json.dump(payload, f, indent=2, default=str)
            return str(json_path)
        except Exception as e:
            errors.append(f"frontend json: {e}")
            return None
