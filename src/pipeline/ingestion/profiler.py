"""
Data Profiler — comprehensive column and dataset profiling
"""
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from pipeline.core.logger import get_logger

logger = get_logger(__name__)


def infer_type(series: pd.Series) -> str:
    s = series.dropna()
    if len(s) == 0:
        return "unknown"
    name = (series.name or "").lower()
    if any(kw in name for kw in ["id", "key", "code", "sku", "uuid"]):
        if s.nunique() / len(s) > 0.9:
            return "id"
    if pd.api.types.is_datetime64_any_dtype(series):
        return "datetime"
    try:
        pd.to_datetime(s.sample(min(100, len(s))))
        return "datetime"
    except Exception:
        pass
    if s.nunique() == 2:
        vals = {str(v).lower() for v in s.unique()}
        if vals.issubset({"true", "false", "1", "0", "yes", "no", "y", "n"}):
            return "boolean"
    if pd.api.types.is_numeric_dtype(series):
        return "numeric"
    try:
        pd.to_numeric(s.sample(min(100, len(s))))
        return "numeric"
    except Exception:
        pass
    if s.nunique() / len(s) < 0.05 and s.nunique() < 50:
        return "categorical"
    return "text"


def numeric_stats(series: pd.Series) -> dict:
    s = series.dropna()
    if len(s) == 0:
        return {}
    return {
        "mean": float(s.mean()),
        "std": float(s.std()),
        "min": float(s.min()),
        "max": float(s.max()),
        "median": float(s.median()),
        "q1": float(s.quantile(0.25)),
        "q3": float(s.quantile(0.75)),
        "skewness": float(s.skew()),
        "kurtosis": float(s.kurtosis()),
        "zeros_count": int((s == 0).sum()),
        "zeros_pct": (s == 0).sum() / len(s) * 100,
    }


def categorical_stats(series: pd.Series) -> dict:
    s = series.dropna()
    if len(s) == 0:
        return {}
    vc = s.value_counts().head(10)
    probs = vc / vc.sum()
    entropy = float(-(probs * np.log2(probs)).sum())
    return {
        "top_values": vc.to_dict(),
        "entropy": entropy,
    }


def datetime_stats(series: pd.Series) -> dict:
    s = series.dropna()
    if len(s) == 0:
        return {}
    try:
        dt = pd.to_datetime(s)
        return {
            "min_date": dt.min().isoformat(),
            "max_date": dt.max().isoformat(),
            "date_range_days": (dt.max() - dt.min()).days,
        }
    except Exception:
        return {}


def detect_outliers(series: pd.Series, method: str = "iqr", threshold: float = 1.5) -> tuple:
    s = series.dropna()
    if len(s) < 4:
        return False, 0, 0.0
    if method == "iqr":
        q1, q3 = s.quantile(0.25), s.quantile(0.75)
        iqr = q3 - q1
        lower, upper = q1 - threshold * iqr, q3 + threshold * iqr
        outliers = (s < lower) | (s > upper)
    else:
        z = np.abs(stats.zscore(s))
        outliers = z > threshold
    count = int(outliers.sum())
    pct = count / len(s) * 100
    return count > 0, count, pct


def compute_correlations(df: pd.DataFrame, threshold: float = 0.7) -> dict[str, dict[str, float]]:
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    if len(numeric_cols) < 2:
        return {}
    corr = df[numeric_cols].corr(method="spearman")
    result = {}
    for col in corr.columns:
        result[col] = {}
        for other in corr.columns:
            if col != other and abs(corr.loc[col, other]) >= threshold:
                result[col][other] = round(float(corr.loc[col, other]), 3)
    return result


def compute_quality(profile) -> tuple:
    issues = []
    score = 100.0
    avg_null = np.mean([c.null_pct for c in profile.columns_profile])
    if avg_null > 20:
        issues.append(f"High missingness: {avg_null:.1f}% avg")
        score -= min(30, avg_null)
    if profile.duplicate_pct > 5:
        issues.append(f"Duplicate rows: {profile.duplicate_pct:.1f}%")
        score -= min(20, profile.duplicate_pct * 2)
    const_cols = [c.name for c in profile.columns_profile if c.is_constant]
    if const_cols:
        issues.append(f"Constant columns: {const_cols}")
        score -= len(const_cols) * 5
    high_card = [c.name for c in profile.columns_profile
                 if c.inferred_type == "categorical" and c.unique_count > 100]
    if high_card:
        issues.append(f"High cardinality categoricals: {high_card}")
        score -= len(high_card) * 3
    return max(0, score), issues


@dataclass
class ColumnProfile:
    name: str
    dtype: str
    inferred_type: str
    null_count: int
    null_pct: float
    unique_count: int
    unique_pct: float
    sample_values: list[Any] = field(default_factory=list)
    mean: float | None = None
    std: float | None = None
    min: float | None = None
    max: float | None = None
    median: float | None = None
    q1: float | None = None
    q3: float | None = None
    skewness: float | None = None
    kurtosis: float | None = None
    zeros_count: int | None = None
    zeros_pct: float | None = None
    top_values: dict[Any, int] | None = None
    entropy: float | None = None
    min_date: str | None = None
    max_date: str | None = None
    date_range_days: int | None = None
    is_constant: bool = False
    is_unique: bool = False
    is_primary_key_candidate: bool = False
    has_outliers: bool = False
    outlier_count: int = 0
    outlier_pct: float = 0.0


@dataclass
class DataProfile:
    file_path: str
    rows: int
    columns: int
    memory_mb: float
    columns_profile: list[ColumnProfile] = field(default_factory=list)
    correlations: dict[str, dict[str, float]] = field(default_factory=dict)
    duplicate_rows: int = 0
    duplicate_pct: float = 0.0
    quality_score: float = 0.0
    quality_issues: list[str] = field(default_factory=list)


class Profiler:
    def __init__(
        self,
        sample_size: int = 10000,
        correlation_threshold: float = 0.7,
        outlier_method: str = "iqr",
        outlier_threshold: float = 1.5,
    ):
        self.sample_size = sample_size
        self.correlation_threshold = correlation_threshold
        self.outlier_method = outlier_method
        self.outlier_threshold = outlier_threshold

    def profile(self, df: pd.DataFrame, file_path: str = "") -> DataProfile:
        logger.info(f"Profiling {df.shape[0]:,} rows × {df.shape[1]} columns")
        profile = DataProfile(
            file_path=file_path,
            rows=df.shape[0],
            columns=df.shape[1],
            memory_mb=df.memory_usage(deep=True).sum() / 1024**2,
        )
        sample_df = df.sample(n=min(self.sample_size, len(df)), random_state=42) if len(df) > self.sample_size else df
        for col in df.columns:
            col_profile = self._profile_column(df[col], sample_df[col] if col in sample_df else None)
            profile.columns_profile.append(col_profile)
        numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
        if len(numeric_cols) > 1:
            profile.correlations = compute_correlations(sample_df[numeric_cols], self.correlation_threshold)
        profile.duplicate_rows = int(df.duplicated().sum())
        profile.duplicate_pct = profile.duplicate_rows / len(df) * 100 if len(df) > 0 else 0.0
        profile.quality_score, profile.quality_issues = compute_quality(profile)
        logger.info(f"Profile complete: quality_score={profile.quality_score:.1f}/100")
        return profile

    def _profile_column(self, series: pd.Series, sample: pd.Series | None = None) -> ColumnProfile:
        s = series.dropna()
        null_count = int(series.isna().sum())
        null_pct = null_count / len(series) * 100 if len(series) > 0 else 0
        unique_count = int(s.nunique())
        unique_pct = unique_count / len(s) * 100 if len(s) > 0 else 0
        inferred_type = infer_type(series)
        sample_vals = s.sample(n=min(5, len(s)), random_state=42).tolist() if len(s) > 0 else []
        profile = ColumnProfile(
            name=series.name,
            dtype=str(series.dtype),
            inferred_type=inferred_type,
            null_count=null_count,
            null_pct=null_pct,
            unique_count=unique_count,
            unique_pct=unique_pct,
            sample_values=sample_vals,
            is_constant=(unique_count <= 1),
            is_unique=(unique_count == len(s) and null_count == 0),
            is_primary_key_candidate=(
                unique_count == len(s) and null_count == 0 and inferred_type in ["id", "text"]
            ),
        )
        if inferred_type == "numeric":
            ns = numeric_stats(s)
            for k, v in ns.items():
                setattr(profile, k, v)
        elif inferred_type == "categorical":
            cs = categorical_stats(s)
            for k, v in cs.items():
                setattr(profile, k, v)
        elif inferred_type == "datetime":
            ds = datetime_stats(s)
            for k, v in ds.items():
                setattr(profile, k, v)
        if inferred_type == "numeric" and len(s) > 0:
            profile.has_outliers, profile.outlier_count, profile.outlier_pct = detect_outliers(
                s, self.outlier_method, self.outlier_threshold
            )
        return profile


def profile_dataframe(df: pd.DataFrame, file_path: str = "", **kwargs) -> DataProfile:
    """Convenience function."""
    return Profiler(**kwargs).profile(df, file_path)
