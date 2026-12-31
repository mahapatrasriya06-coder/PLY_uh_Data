"""
Domain Registry — Load domain YAMLs, compile patterns, provide lookup
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from pipeline.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class DomainConfig:
    name: str
    display_name: str
    description: str
    keywords: list[str]
    patterns: list[str]
    typical_steps: list[str]
    target_metrics: list[str] = field(default_factory=list)
    business_rules: list[dict] = field(default_factory=list)
    dashboard_layout: dict = field(default_factory=lambda: {"kpis": [], "charts": []})
    _compiled_patterns: list = field(default_factory=list)

    def __post_init__(self):
        if not self._compiled_patterns:
            self._compiled_patterns = [re.compile(p, re.IGNORECASE) for p in self.patterns]

    def score_column(self, col_name: str, sample_values: list[str]) -> float:
        """Score how well this column matches domain (0.0 - 1.0)"""
        score = 0.0
        text = ' '.join([col_name] + [str(v) for v in sample_values[:10]]).lower()

        # Keyword matching
        for kw in self.keywords:
            if kw.lower() in text:
                score += 0.3

        # Pattern matching
        for pattern in self._compiled_patterns:
            if pattern.search(text):
                score += 0.4

        return min(1.0, score)


class DomainRegistry:
    def __init__(self, domains_dir: Path):
        self.domains_dir = Path(domains_dir)
        self._domains: dict[str, DomainConfig] = {}
        self._load_all()

    def _load_all(self):
        for yaml_file in self.domains_dir.glob("*.yaml"):
            with open(yaml_file) as f:
                data = yaml.safe_load(f)
            if data and "domain" in data:
                config = DomainConfig(
                    name=data["domain"],
                    display_name=data.get("display_name", data["domain"]),
                    description=data.get("description", ""),
                    keywords=data.get("keywords", []),
                    patterns=data.get("patterns", []),
                    typical_steps=data.get("typical_steps", []),
                    target_metrics=data.get("target_metrics", []),
                    business_rules=data.get("business_rules", []),
                    dashboard_layout=data.get("dashboard_layout", {"kpis": [], "charts": []}),
                )
                self._domains[config.name] = config
                logger.info(f"Loaded domain: {config.name}")

    def get(self, name: str) -> DomainConfig | None:
        return self._domains.get(name)

    def all(self) -> list[DomainConfig]:
        return list(self._domains.values())

    def names(self) -> list[str]:
        return list(self._domains.keys())
