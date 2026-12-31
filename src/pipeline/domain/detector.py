"""
Domain Detector — Score DataProfile against registered domains
"""
from dataclasses import dataclass

from pipeline.domain.registry import DomainRegistry
from pipeline.ingestion.profiler import DataProfile


@dataclass
class DomainDetectionResult:
    domain: str
    confidence: float
    all_scores: list[tuple[str, float]]
    method: str = "keyword+pattern"


def detect_domain(
    profile: DataProfile,
    registry: DomainRegistry,
    confidence_threshold: float = 0.6,
    override: str | None = None
) -> DomainDetectionResult:
    """Detect business domain from data profile."""

    if override:
        domain_config = registry.get(override)
        if domain_config:
            return DomainDetectionResult(
                domain=override,
                confidence=1.0,
                all_scores=[(override, 1.0)],
                method="override"
            )

    # Score each domain against all columns
    domain_scores = []
    for domain_config in registry.all():
        total_score = 0.0
        matched_cols = 0

        for col_profile in profile.columns_profile:
            sample_strs = [str(v) for v in col_profile.sample_values]
            col_score = domain_config.score_column(col_profile.name, sample_strs)
            if col_score > 0:
                total_score += col_score
                matched_cols += 1

        # Average score across matched columns
        avg_score = total_score / matched_cols if matched_cols > 0 else 0.0
        domain_scores.append((domain_config.name, avg_score))

    # Sort by score descending
    domain_scores.sort(key=lambda x: x[1], reverse=True)

    best_domain, best_score = domain_scores[0] if domain_scores else ("generic", 0.0)

    if best_score < confidence_threshold:
        best_domain = "generic"
        best_score = 0.0

    return DomainDetectionResult(
        domain=best_domain,
        confidence=best_score,
        all_scores=domain_scores
    )
