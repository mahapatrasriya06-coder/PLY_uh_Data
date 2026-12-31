from pathlib import Path

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_project_root() -> Path:
    """Find the project root by looking for pyproject.toml."""
    current = Path(__file__).resolve()
    for parent in current.parents:
        if (parent / "pyproject.toml").exists():
            return parent
    # Fallback to current working directory
    return Path.cwd()


_PROJECT_ROOT = _find_project_root()


class ApprovalConfig(BaseModel):
    mode: str = "interactive"
    save_state: bool = True
    state_dir: str = "state"


class DomainDetectionConfig(BaseModel):
    use_llm: bool = False
    confidence_threshold: float = 0.6


class ProcessingConfig(BaseModel):
    missing_threshold_drop: float = 0.9
    missing_threshold_impute: float = 0.5
    outlier_method: str = "iqr"
    outlier_threshold: float = 1.5
    scaling_method: str = "robust"
    max_cardinality_onehot: int = 50


class OutputConfig(BaseModel):
    formats: list[str] = ["parquet", "csv"]
    partition_by: str = "date"
    generate_report: bool = True
    report_dir: str = "exports/reports"
    dashboard_dir: str = "exports/dashboard"
    frontend_dir: str = "exports/frontend"


class LoggingConfig(BaseModel):
    level: str = "INFO"
    file: str = "pipeline.log"


class PipelineConfig(BaseModel):
    name: str = "dataforge"
    version: str = "1.0.0"
    approval: ApprovalConfig = Field(default_factory=ApprovalConfig)
    domain_detection: DomainDetectionConfig = Field(default_factory=DomainDetectionConfig)
    processing: ProcessingConfig = Field(default_factory=ProcessingConfig)
    output: OutputConfig = Field(default_factory=OutputConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="DATAFORGE_", extra="ignore")

    config_path: Path = _PROJECT_ROOT / "config/app.yaml"
    domains_dir: Path = _PROJECT_ROOT / "domains"

    def load_pipeline_config(self) -> PipelineConfig:
        if not self.config_path.exists():
            return PipelineConfig()  # all defaults
        with open(self.config_path) as f:
            data = yaml.safe_load(f) or {}
        return PipelineConfig(**data.get("pipeline", {}))

    def load_domain_config(self, name: str) -> dict:
        path = self.domains_dir / f"{name}.yaml"
        if not path.exists():
            return {}
        with open(path) as f:
            return yaml.safe_load(f) or {}


settings = Settings()
