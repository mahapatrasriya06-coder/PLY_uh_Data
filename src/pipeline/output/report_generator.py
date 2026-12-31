"""
ReportGenerator — HTML (Jinja2 + responsive CSS) and Markdown reports

Produces:
  exports/reports/
    {pipeline_id}.html    — full styled report
    {pipeline_id}.md      — Markdown fallback
"""

from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Template

from pipeline.core.logger import get_logger

logger = get_logger(__name__)


# ----------------------------------------------------------------------
# Jinja2 HTML template (responsive, self-contained)
# ----------------------------------------------------------------------

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DataForge Report — {{ pipeline_id }}</title>
<style>
  :root {
    --primary: #2c3e50;
    --accent: #3498db;
    --ok: #27ae60;
    --bad: #e74c3c;
    --warn: #f39c12;
    --bg: #f7f9fb;
    --card: #ffffff;
    --muted: #7f8c8d;
  }
  * { box-sizing: border-box; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    margin: 0; background: var(--bg); color: var(--primary); line-height: 1.5;
  }
  .container { max-width: 1100px; margin: 0 auto; padding: 24px; }
  header {
    background: linear-gradient(135deg, var(--primary), #34495e);
    color: white; padding: 32px 24px; border-radius: 0 0 12px 12px;
  }
  header h1 { margin: 0 0 8px 0; font-size: 28px; }
  header .meta { opacity: 0.85; font-size: 14px; }
  h2 { margin-top: 36px; border-bottom: 2px solid #ecf0f1; padding-bottom: 8px; }
  .cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 14px; margin: 20px 0; }
  .card {
    background: var(--card); border-radius: 10px; padding: 16px 20px;
    box-shadow: 0 1px 4px rgba(0,0,0,0.08);
  }
  .card .label { font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.5px; }
  .card .value { font-size: 22px; font-weight: 700; margin-top: 4px; word-break: break-word; }
  .card .value.ok { color: var(--ok); }
  .card .value.bad { color: var(--bad); }
  table {
    border-collapse: collapse; width: 100%; background: var(--card);
    border-radius: 10px; overflow: hidden; box-shadow: 0 1px 4px rgba(0,0,0,0.08);
    font-size: 14px;
  }
  th, td { padding: 10px 14px; text-align: left; border-bottom: 1px solid #ecf0f1; }
  th { background: var(--primary); color: white; font-weight: 600; }
  tr:last-child td { border-bottom: none; }
  tr:hover td { background: #f4f8fb; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 12px; font-size: 12px; font-weight: 600; }
  .badge.ok { background: #d5f5e3; color: var(--ok); }
  .badge.bad { background: #fdecea; color: var(--bad); }
  .badge.warn { background: #fef5e7; color: var(--warn); }
  ul.issues { background: var(--card); border-radius: 10px; padding: 16px 16px 16px 36px; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }
  .preview { overflow-x: auto; }
  .preview table td { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; white-space: nowrap; }
  footer { margin: 40px 0 24px 0; color: var(--muted); font-size: 12px; text-align: center; }
  @media (max-width: 600px) {
    .container { padding: 12px; }
    header h1 { font-size: 22px; }
  }
</style>
</head>
<body>
  <header>
    <div class="container">
      <h1>🔧 DataForge Pipeline Report</h1>
      <div class="meta">
        Pipeline <strong>{{ pipeline_id }}</strong> ·
        Input <strong>{{ input_file }}</strong> ·
        Generated {{ generated_at }}
      </div>
    </div>
  </header>

  <div class="container">

    <h2>📌 Summary</h2>
    <div class="cards">
      <div class="card">
        <div class="label">Status</div>
        <div class="value {{ 'ok' if status == 'completed' else 'bad' }}">{{ status }}</div>
      </div>
      <div class="card">
        <div class="label">Domain</div>
        <div class="value">{{ domain or '—' }}</div>
      </div>
      <div class="card">
        <div class="label">Confidence</div>
        <div class="value">{{ '%.2f'|format(domain_confidence) }}</div>
      </div>
      <div class="card">
        <div class="label">Quality Score</div>
        <div class="value {{ 'ok' if (quality_score or 0) >= 70 else 'bad' }}">{{ '%.1f'|format(quality_score or 0) }}/100</div>
      </div>
      <div class="card">
        <div class="label">Rows</div>
        <div class="value">{{ '{:,}'.format(rows) }}</div>
      </div>
      <div class="card">
        <div class="label">Columns</div>
        <div class="value">{{ columns }}</div>
      </div>
      <div class="card">
        <div class="label">Steps</div>
        <div class="value">{{ steps_ok }}/{{ steps_total }}</div>
      </div>
    </div>

    <h2>📈 KPIs</h2>
    {% if kpis %}
    <div class="cards">
      {% for name, value in kpis.items() %}
      <div class="card">
        <div class="label">{{ name | replace('_', ' ') }}</div>
        <div class="value">{{ value }}</div>
      </div>
      {% endfor %}
    </div>
    {% else %}
    <p>No KPIs computed.</p>
    {% endif %}

    <h2>⚠️ Quality Issues</h2>
    {% if quality_issues %}
    <ul class="issues">
      {% for issue in quality_issues %}
      <li>{{ issue }}</li>
      {% endfor %}
    </ul>
    {% else %}
    <p><span class="badge ok">clean</span> No quality issues detected.</p>
    {% endif %}

    <h2>🛠️ Step Results</h2>
    {% if steps %}
    <table>
      <tr><th>#</th><th>Step</th><th>Status</th><th>Input</th><th>Output</th><th>Details</th></tr>
      {% for r in steps %}
      <tr>
        <td>{{ loop.index }}</td>
        <td><strong>{{ r.step_type }}</strong></td>
        <td><span class="badge {{ 'ok' if r.status == 'completed' else 'bad' }}">{{ r.status }}</span></td>
        <td>{{ r.input_shape[0] }}×{{ r.input_shape[1] }}</td>
        <td>{{ r.output_shape[0] }}×{{ r.output_shape[1] }}</td>
        <td>{{ r.error or r.message }}</td>
      </tr>
      {% endfor %}
    </table>
    {% else %}
    <p>No steps executed.</p>
    {% endif %}

    {% if preview_rows %}
    <h2>👀 Data Preview (first {{ preview_rows | length }} rows)</h2>
    <div class="preview">
      <table>
        <tr>{% for col in preview_columns %}<th>{{ col }}</th>{% endfor %}</tr>
        {% for row in preview_rows %}
        <tr>{% for cell in row %}<td>{{ cell }}</td>{% endfor %}</tr>
        {% endfor %}
      </table>
    </div>
    {% endif %}

    <footer>Generated by DataForge v1.0 · {{ generated_at }}</footer>
  </div>
</body>
</html>"""


# ----------------------------------------------------------------------
# Report generator
# ----------------------------------------------------------------------

class ReportGenerator:
    """Generate HTML (Jinja2) and Markdown reports from pipeline state."""

    def __init__(self, project_root: Path, report_dir: str = "exports/reports"):
        self.project_root = Path(project_root)
        self.report_dir = self.project_root / report_dir
        self.report_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------

    def build_context(
        self,
        pipeline_id: str,
        input_file: str,
        status: str,
        domain: dict | None,
        profile: dict | None,
        step_results: list[dict],
        kpis: dict | None = None,
        preview_df=None,
    ) -> dict[str, Any]:
        """Build the template context dict from pipeline state."""
        domain = domain or {}
        profile = profile or {}
        kpis = kpis or {}

        steps = []
        for r in step_results or []:
            steps.append({
                "step_type": r.get("step_type", r.get("name", "?")),
                "status": r.get("status", "?"),
                "input_shape": r.get("input_shape", [0, 0]),
                "output_shape": r.get("output_shape", [0, 0]),
                "message": r.get("message", ""),
                "error": r.get("error"),
            })

        preview_rows, preview_columns = [], []
        if preview_df is not None and len(preview_df) > 0:
            head = preview_df.head(10)
            preview_columns = [str(c) for c in head.columns]
            preview_rows = [[str(v) for v in row] for row in head.itertuples(index=False)]

        return {
            "pipeline_id": pipeline_id,
            "input_file": input_file,
            "status": status,
            "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "domain": domain.get("name"),
            "domain_confidence": float(domain.get("confidence", 0.0) or 0.0),
            "quality_score": profile.get("quality_score"),
            "quality_issues": profile.get("quality_issues") or [],
            "rows": int(profile.get("rows", 0) or 0),
            "columns": int(profile.get("columns", 0) or 0),
            "steps": steps,
            "steps_total": len(steps),
            "steps_ok": sum(1 for s in steps if s["status"] == "completed"),
            "kpis": kpis,
            "preview_columns": preview_columns,
            "preview_rows": preview_rows,
        }

    # ------------------------------------------------------------------

    def generate_html(self, context: dict[str, Any]) -> str:
        """Render the HTML report and write it to disk. Returns the path."""
        template = Template(HTML_TEMPLATE)
        html = template.render(**context)

        path = self.report_dir / f"{context['pipeline_id']}.html"
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
        logger.info(f"HTML report: {path}")
        return str(path)

    def generate_markdown(self, context: dict[str, Any]) -> str:
        """Render a Markdown fallback report. Returns the path."""
        lines = []
        lines.append("# DataForge Pipeline Report")
        lines.append("")
        lines.append(f"- **Pipeline:** `{context['pipeline_id']}`")
        lines.append(f"- **Input:** `{context['input_file']}`")
        lines.append(f"- **Status:** {context['status']}")
        lines.append(f"- **Domain:** {context['domain'] or '—'} (confidence {context['domain_confidence']:.2f})")
        lines.append(f"- **Quality Score:** {(context['quality_score'] or 0):.1f}/100")
        lines.append(f"- **Rows:** {context['rows']:,} · **Columns:** {context['columns']}")
        lines.append(f"- **Generated:** {context['generated_at']}")
        lines.append("")

        if context["kpis"]:
            lines.append("## KPIs")
            lines.append("")
            lines.append("| KPI | Value |")
            lines.append("|-----|-------|")
            for name, value in context["kpis"].items():
                lines.append(f"| {name.replace('_', ' ')} | {value} |")
            lines.append("")

        lines.append("## Quality Issues")
        lines.append("")
        if context["quality_issues"]:
            for issue in context["quality_issues"]:
                lines.append(f"- ⚠️ {issue}")
        else:
            lines.append("✅ No quality issues detected.")
        lines.append("")

        lines.append("## Step Results")
        lines.append("")
        if context["steps"]:
            lines.append("| # | Step | Status | Input | Output | Details |")
            lines.append("|---|------|--------|-------|--------|---------|")
            for i, r in enumerate(context["steps"], 1):
                ins = "×".join(map(str, r["input_shape"]))
                outs = "×".join(map(str, r["output_shape"]))
                detail = r["error"] or r["message"] or ""
                lines.append(f"| {i} | {r['step_type']} | {r['status']} | {ins} | {outs} | {detail} |")
        else:
            lines.append("_No steps executed._")
        lines.append("")

        if context["preview_columns"]:
            lines.append("## Data Preview")
            lines.append("")
            lines.append("| " + " | ".join(context["preview_columns"]) + " |")
            lines.append("|" + "|".join(["---"] * len(context["preview_columns"])) + "|")
            for row in context["preview_rows"]:
                lines.append("| " + " | ".join(row) + " |")
            lines.append("")

        lines.append("---")
        lines.append(f"_Generated by DataForge v1.0 · {context['generated_at']}_")

        path = self.report_dir / f"{context['pipeline_id']}.md"
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        logger.info(f"Markdown report: {path}")
        return str(path)
