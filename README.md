# DataForge

**Enterprise-grade data pipeline: CSV → Trusted Data Products**

DataForge ingests raw CSV files, automatically detects the business domain, profiles data quality, and executes modular transformations with human-in-the-loop approval — producing dashboards, frontend metadata, and reports.

```
CSV file
  → Ingest (smart encoding/delimiter detection)
  → Profile (types, stats, outliers, quality score)
  → Detect Domain (retail / financial / IoT / custom)
  → Plan Steps (domain-typical transformations)
  → Approve (interactive Rich prompts or --auto)
  → Execute (cleaning → features → scaling → validation)
  → Output (Parquet, JSON, HTML, Markdown)
```

---

## Features

- 🔍 **Smart ingestion** — auto-detects encoding (charset-normalizer) and delimiter (`, ; \t | :`), chunked loading for large files
- 📊 **Comprehensive profiling** — type inference, numeric/categorical/datetime stats, IQR/Z-score outlier detection, Spearman correlations, 0–100 quality score
- 🏷️ **Domain detection** — keyword + regex scoring against pluggable domain YAMLs
- ⚖️ **Human-in-the-loop** — interactive approval via Rich prompts, or `--auto` for CI
- 🧩 **13 modular steps** — cleaning, preprocessing, validation (all registry-based)
- 💾 **State persistence** — YAML state snapshots after every stage; resume failed pipelines
- 📦 **Multi-format output** — dashboard Parquet (wide/tidy/KPIs/partitioned), frontend JSON, HTML + Markdown reports
- 🐳 **Docker + CI** — multi-stage Dockerfile, GitHub Actions (lint → typecheck → test → integration → docker)

---

## Installation

Requires **Python 3.11+**.

```bash
git clone <repo-url> && cd PLY_uh_Data
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -e ".[dev]"
```

Verify:

```bash
dataforge --version
```

---

## Quickstart

```bash
# Profile a CSV (prints rich tables + quality score)
dataforge analyze data/raw/sample.csv

# Run the full pipeline, auto-approve all steps (CI mode)
dataforge run data/raw/sample.csv --auto

# Force a specific domain
dataforge run data/raw/sample.csv --auto --domain retail_sales

# Interactive mode — Rich prompts per step
dataforge run data/raw/sample.csv

# Resume a failed pipeline
dataforge run --resume pipe_20261215_120000_abc123 --auto

# Inspect / clean saved pipeline states
dataforge list-states
dataforge delete-state pipe_20261215_120000_abc123
```

### Web UI (Streamlit)

A browser UI wrapping the same pipeline — upload or pick a CSV, run it, inspect profile/steps/results, and download all outputs:

```bash
make web-install   # one-time: installs streamlit
make web           # launch at http://localhost:8501
# or
dataforge web --host localhost --port 8501
```

Features: CSV upload or pick from `data/raw/`, domain override, quality profile tables, step results, KPI cards + timeseries charts (from the frontend JSON export), embedded HTML report, download buttons (Parquet/CSV/JSON/HTML/MD), and a History tab to revisit past runs. Approval always runs in auto mode in the web UI (interactive approval needs the terminal CLI).

### Outputs

| Directory | Contents |
|-----------|----------|
| `exports/dashboard/` | `{id}.parquet` (wide), `{id}_tidy.parquet`, `{id}_kpis.parquet`, `{id}_partitioned/` (Hive-style date partitions), `{id}.csv` |
| `exports/frontend/` | `{id}.json` — metadata, schema, KPIs, timeseries, filters, entities, chart configs |
| `exports/reports/` | `{id}.html` (styled report), `{id}.md` (Markdown fallback) |
| `state/` | `{pipeline_id}.yaml` — full state snapshot for resume/audit |

---

## CLI Commands

| Command | Description |
|---------|-------------|
| `analyze FILE` | Profile a CSV — summary panel + column table. Options: `--sample N`, `--output profile.yaml` |
| `run FILE` | Full pipeline. Options: `--auto`, `--resume ID`, `--domain NAME` |
| `web` | Launch the Streamlit web UI. Options: `--host`, `--port` |
| `list-states` | Table of saved pipeline states |
| `delete-state ID` | Delete a saved state |
| `--version` / `--verbose` | Global options |

---

## Architecture

```
src/pipeline/
├── cli.py                    # Typer CLI (analyze, run, list-states, delete-state)
├── core/
│   ├── config.py             # Pydantic Settings (config/app.yaml + env vars)
│   ├── state.py              # PipelineState + StateManager (YAML persistence)
│   ├── logger.py             # Rich console + rotating file logging
│   ├── runner.py             # PipelineRunner — 7-stage orchestration
│   └── approval.py           # ApprovalManager — interactive/auto modes
├── ingestion/
│   ├── loader.py             # CSVLoader — encoding/delimiter detection, chunked
│   └── profiler.py           # Profiler — DataProfile/ColumnProfile, quality score
├── domain/
│   ├── registry.py           # DomainRegistry — loads domains/*.yaml
│   └── detector.py           # detect_domain() — keyword+pattern scoring
├── steps/
│   ├── base.py               # BaseStep, StepPlan, StepResult, StepRegistry
│   ├── cleaning/             # missing_values, duplicates, type_conversion
│   ├── preprocessing/        # outliers, datetime_features, feature_engineering, scaling
│   └── validation/           # business_rules, schema_validation,
│                             # data_quality_tests, categorization
└── output/
    ├── exporter.py           # DataExporter — dashboard Parquet + frontend JSON
    └── report_generator.py   # Jinja2 HTML + Markdown reports
```

### Pipeline stages & state

Every stage persists to `state/{pipeline_id}.yaml` (profile → domain → step_plans → approvals → step_results → current_stage), so failed pipelines can be resumed and every run is auditable.

---

## Built-in Domains

| Domain | Keywords/Patterns | Typical Steps |
|--------|-------------------|---------------|
| `retail_sales` | date, quantity, price, store, product, sku… | cleaning → outliers → datetime_features → feature_engineering → scaling → business_rules |
| `financial_transactions` | amount, balance, debit, credit, merchant… | cleaning → outliers → categorization → business_rules → quality tests |
| `iot_sensor` | timestamp, sensor_id, temperature, reading… | cleaning → datetime_features → scaling → quality tests |
| `custom` | — (template) | generic cleaning → features → rules → quality tests |

Domain detection scores every column against each domain's keywords (+0.3 each) and regex patterns (+0.4 each), averages across matched columns, and falls back to `custom` when confidence < threshold (default 0.6).

---

## Step Catalog (13 steps)

**Cleaning:** `missing_values` (auto/drop/impute), `duplicates` (exact/subset), `type_conversion` (datetime/numeric/category)

**Preprocessing:** `outliers` (IQR/Z-score, flag/cap/remove), `datetime_features` (15+ cyclical features), `feature_engineering` (revenue, rolling stats, lags, interactions), `scaling` (robust/standard/minmax/quantile)

**Validation:** `business_rules` (YAML-driven), `schema_validation` (Great Expectations skeleton), `data_quality_tests` (completeness/uniqueness/freshness/distribution), `categorization` (keyword-based)

All steps share one interface:

```python
class BaseStep(ABC):
    step_type: str
    description: str
    def execute(self, df: pd.DataFrame) -> pd.DataFrame: ...
    def get_plan(self) -> StepPlan: ...
```

---

## Extending DataForge

### Add a domain (YAML only, no code)

Create `domains/my_domain.yaml`:

```yaml
domain: my_domain
display_name: "My Domain"
description: "What this domain is"
keywords: [column, name, hints]
patterns: [".*_id$", "(revenue|amount)"]
target_metrics: [total, average]
typical_steps:
  - missing_values
  - duplicates
  - type_conversion
  - outliers
business_rules:
  - column: amount
    rule: "!= 0"
    severity: warning
    message: "Zero amounts may be errors"
dashboard_layout:
  kpis: [total, average]
  charts:
    - type: line
      x: date
      y: amount
```

### Add a step (one file)

Create `src/pipeline/steps/preprocessing/my_step.py`:

```python
from pipeline.steps.base import BaseStep, StepRegistry

@StepRegistry.register("my_step")
class MyStep(BaseStep):
    step_type = "my_step"
    description = "What this step does"

    def __init__(self, param: str = "default"):
        super().__init__(param=param)

    def execute(self, df):
        df = df.copy()
        # ... transform ...
        return df

    def get_metrics(self):
        return {}
```

Then import it in `core/runner.py` (the registration happens at import) and add default params to `STEP_CONFIG_MAP`.

---

## Development

```bash
make install      # editable install with dev deps
make test         # pytest + coverage (31 tests)
make lint         # ruff check
make format       # ruff auto-format
make typecheck    # mypy (core + domain)
make ci           # lint + typecheck + test
make clean        # remove caches
```

### Docker

```bash
make docker-build                  # multi-stage build, non-root, healthcheck
make docker-run                    # run pipeline on sample.csv in container
docker compose --profile dev up jupyter   # Jupyter Lab at :8888
```

### CI

`.github/workflows/ci.yml` runs on every push: **Ruff → MyPy → Pytest+coverage → CLI integration → Docker build+smoke test**.

---

## Testing

```bash
make test
```

31 tests cover: loader (delimiter/encoding/chunking), profiler (types, duplicates, empty-data regression), domain registry/detector, all 11 step types, state manager, approval manager, full pipeline E2E (including rejected-step and empty-CSV regressions), exporter KPIs, and report generation. Coverage: ~74%.

---

## Configuration

`config/app.yaml` (or `DATAFORGE_*` env vars):

```yaml
pipeline:
  approval:
    mode: interactive        # interactive | auto
    state_dir: state
  domain_detection:
    confidence_threshold: 0.6
  processing:
    outlier_method: iqr
    scaling_method: robust
  output:
    formats: [parquet, csv]
    generate_report: true
    dashboard_dir: exports/dashboard
    frontend_dir: exports/frontend
    report_dir: exports/reports
```

---

## Project Structure

```
PLY_uh_Data/
├── config/app.yaml           # Pipeline configuration
├── domains/                  # Domain definitions (YAML)
├── src/pipeline/             # The package (see Architecture)
├── tests/test_pipeline.py    # Test suite
├── notebooks/                # Dev diary (01–10) + demo.ipynb
├── data/raw/                 # Sample & synthetic datasets
├── exports/                  # Generated outputs
├── state/                    # Pipeline state snapshots
├── Dockerfile                # Multi-stage, non-root
├── docker-compose.yml        # pipeline + jupyter (dev profile)
├── Makefile                  # Dev workflow targets
└── .github/workflows/ci.yml  # CI pipeline
```

---

## License

MIT

---

**DataForge v1.0** — from raw CSV to trusted data products. 🚀