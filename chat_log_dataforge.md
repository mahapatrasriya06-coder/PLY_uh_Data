# DataForge Chat Log — Project Guidance

**Project:** PLY_uh_Data (DataForge v1.0.0)  
**Path:** `/Users/sriyamahapatra/Documents/Project/PLY_uh_Data`  
**Status:** Complete & runnable (Beta)  
**Python:** 3.13.15 (requires 3.11+)  
**Generated:** Fri Jan 01 2027

---

## 1. Project Overview

DataForge is an enterprise data pipeline: **CSV → Trusted Data Products**.

Pipeline stages:
1. **Ingest** — smart encoding/delimiter detection, chunked loading
2. **Profile** — type inference, stats, outliers, quality score (0–100)
3. **Detect Domain** — keyword + regex scoring against pluggable domain YAMLs
4. **Plan Steps** — domain-typical transformations
5. **Approve** — interactive Rich prompts or `--auto` for CI
6. **Execute** — cleaning → features → scaling → validation
7. **Output** — Parquet, JSON, HTML, Markdown

Built-in domains: `retail_sales`, `financial_transactions`, `iot_sensor`, `custom`  
13 modular steps across cleaning, preprocessing, and validation.

---

## 2. Is the Project Complete?

**Yes — functionally complete and working.**

Evidence:
- CLI installed: `dataforge --version` → `DataForge v1.0.0`
- `pipeline.log` shows dozens of successful end-to-end runs across multiple datasets
- All 4 domain YAMLs exist
- 31 tests cover loader, profiler, domain detection, all step types, state, approval, runner E2E, exporter, and reports
- Dockerfile, docker-compose, GitHub Actions CI, Makefile, and Streamlit web UI are all present

### Git State (uncommitted changes on `main`)
Modified: `.gitignore`, `Makefile`, `README.md`, `pyproject.toml`, `src/pipeline/cli.py`  
Untracked: `web/` (Streamlit UI)

These look like feature additions/enhancements, not breakage.

---

## 3. Environment Setup

### Activate the virtual environment
```bash
cd /Users/sriyamahapatra/Documents/Project/PLY_uh_Data
source venv/bin/activate
```

### Verify installation
```bash
dataforge --version
# Expected: DataForge v1.0.0
```

Installed packages include: pandas 3.1.2, pyarrow 26.0.1, rich 15.0.0, typer 0.35.0, streamlit 1.69.0, dataforge 1.0.0 (editable).

---

## 4. How to Run the Pipeline

### Option A: Command Line (fastest)

| Goal | Command |
|------|---------|
| Profile a CSV only | `dataforge analyze data/raw/sample.csv` |
| Full pipeline (auto-approve, CI mode) | `dataforge run data/raw/sample.csv --auto` |
| Full pipeline (interactive prompts) | `dataforge run data/raw/sample.csv` |
| Force a specific domain | `dataforge run data/raw/sample.csv --auto --domain retail_sales` |
| Resume a failed run | `dataforge run --resume <pipeline_id> --auto` |
| List saved states | `dataforge list-states` |
| Delete a state | `dataforge delete-state <id>` |
| Show version | `dataforge --version` |

Outputs go to:
- `exports/dashboard/` — Parquet (wide/tidy/KPIs/partitioned) + CSV
- `exports/frontend/` — `{id}.json` (metadata, KPIs, timeseries, filters, entities, chart configs)
- `exports/reports/` — `{id}.html` and `{id}.md`
- `state/` — `{pipeline_id}.yaml` (full state snapshot for resume/audit)

### Option B: Web UI (Streamlit)
```bash
source venv/bin/activate
streamlit run web/app.py
```
Open **http://localhost:8501**

UI features:
- Upload CSV or pick from `data/raw/`
- Domain override (or auto-detect)
- Approval always runs in auto mode in the web UI
- Tabs: Profile, Steps, Results, Downloads, History
- Download buttons for Parquet/CSV/JSON/HTML/MD

Or via Makefile:
```bash
make web-install   # one-time, if streamlit not installed
make web           # launch at http://localhost:8501
```

### Option C: Docker
```bash
make docker-build
make docker-run   # runs pipeline on sample.csv inside container
```

### Option D: Run Tests
```bash
pytest tests/ -v
# or: make test
```

---

## 5. How to Use Your Own Dataset

Your CSV needs:
- A **header row** (column names on line 1)
- Any common delimiter (`, ; \t | :`) — auto-detected
- Any common encoding (UTF-8, ASCII, latin-1, cp1250, etc.) — auto-detected

### Command line
```bash
source venv/bin/activate
dataforge run /path/to/your/data.csv --auto
dataforge run /path/to/your/data.csv --auto --domain retail_sales
dataforge analyze /path/to/your/data.csv   # profile only, no transform
```

### Web UI
1. `streamlit run web/app.py`
2. Sidebar → Data source → **Upload CSV** (drag & drop your file)
3. Sidebar → Domain → **Auto-detect** (or pick one)
4. Click **🚀 Run pipeline**
5. Use **Downloads** tab to save outputs

---

## 6. Accuracy / Reliability Notes

DataForge is a **deterministic ETL pipeline, not a machine-learning model**. There is no single "accuracy" number — it does not make predictions to score against ground truth.

| Aspect | Reliability | Notes |
|--------|-------------|-------|
| Project maturity | Beta | `pyproject.toml` classifies as Development Status :: 4 - Beta |
| Domain detection | Good for named columns | Falls back to `custom` if confidence < 0.6 |
| Data profiling | Generally works | Some incorrect type inference observed (numeric columns inferred as datetime). Quality score is heuristic. |
| Cleaning/transform steps | Reliable | All 11 steps tested individually; pipeline completes end-to-end on many datasets |
| Export/reporting | Mostly reliable | Non-fatal issues: tidy parquet column mismatch, 1024-partition limit on large data |

Known non-fatal issues from logs:
- `Could not plan step 'interpolation'` / `anomaly_detection` — referenced in domain YAMLs but not implemented; pipeline skips and continues
- `tidy parquet: value_name (value) cannot match an element in the DataFrame columns` — export error on some IoT runs
- Partitioned parquet fails beyond 1,024 partitions on very large data

**Bottom line:** Trust it for exploratory data cleaning and profiling. For production-critical data, validate outputs independently.

---

## 7. File Structure — What to Keep vs Delete

### ✅ Keep (core project — do not delete)
```
README.md
pyproject.toml
requirements.txt
Makefile
Dockerfile
docker-compose.yml
config/app.yaml
domains/
src/pipeline/
data/raw/
tests/
web/app.py
.github/
.gitignore
```

### 🧹 Safe to delete (regenerated automatically)
| File/Folder | What it is | How to recreate |
|-------------|-----------|-----------------|
| `venv/` | Python virtual environment | `python -m venv venv && pip install -e ".[dev]"` |
| `state/` | Pipeline state snapshots | Recreated on `dataforge run` |
| `exports/` | Generated Parquet/JSON/HTML reports | Recreated on every pipeline run |
| `__pycache__/` | Python bytecode cache | Recreated automatically |
| `.mypy_cache/`, `.pytest_cache/`, `.ruff_cache/` | Tool caches | Recreated by respective tools |
| `.coverage`, `pipeline.log` | Log/coverage data | Recreated on test/run |
| `src/dataforge.egg-info/` | Editable install metadata | `pip install -e .` |

### 📎 Optional (delete if not needed)
- `notebooks/` — dev scratchpad
- `test_notebook.ipynb`, `test_output.yaml`, `test_profile.yaml`, `test_profile_output.yaml`, `profile.yaml` — one-off test artifacts

---

## 8. Quick Cleanup Command (run when ready)

```bash
cd /Users/sriyamahapatra/Documents/Project/PLY_uh_Data

rm -rf venv/ state/ exports/ .coverage pipeline.log
rm -rf src/dataforge.egg-info/
find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
rm -rf .mypy_cache .pytest_cache .ruff_cache

# Reinstall and verify
python -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
dataforge --version
```

---

## 9. Project Structure (clean)

```
PLY_uh_Data/
├── .github/
├── .gitignore
├── config/
│   └── app.yaml
├── data/
│   └── raw/
│       ├── sample.csv
│       └── ...other CSVs
├── domains/
│   ├── custom_template.yaml
│   ├── financial.yaml
│   ├── iot.yaml
│   └── retail.yaml
├── docker-compose.yml
├── Dockerfile
├── Makefile
├── pyproject.toml
├── README.md
├── requirements.txt
├── src/
│   └── pipeline/
│       ├── cli.py
│       ├── core/
│       ├── domain/
│       ├── ingestion/
│       ├── output/
│       └── steps/
├── tests/
│   └── test_pipeline.py
└── web/
    └── app.py
```

---

## 10. Common Troubleshooting

| Problem | Fix |
|---------|-----|
| `streamlit: command not found` | `pip install streamlit` |
| `ModuleNotFoundError: No module named 'pipeline'` | Activate venv and run from project root |
| Port 8501 in use | `streamlit run web/app.py --server.port 8502` |
| Pipeline fails on empty CSV | Edge case handled in later runs; use `--auto` |
| Unknown step warnings (`interpolation`, `anomaly_detection`) | Non-fatal; pipeline continues |

---

**End of chat log.**