"""
DataForge CLI — Typer commands for pipeline operations
"""

from dataclasses import asdict
from pathlib import Path

import typer
import yaml
from rich import print as rprint
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from pipeline.core.config import settings
from pipeline.core.logger import get_logger, setup_logging
from pipeline.core.runner import PipelineRunner
from pipeline.core.state import StateManager
from pipeline.ingestion.loader import load_csv
from pipeline.ingestion.profiler import DataProfile, profile_dataframe

app = typer.Typer(
    name="dataforge",
    help="DataForge: Enterprise Data Pipeline — CSV → Trusted Data Products",
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()
logger = get_logger(__name__)


def version_callback(value: bool):
    if value:
        from pipeline.core.config import settings
        rprint(f"[bold]DataForge[/bold] v{settings.load_pipeline_config().version}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(False, "--version", "-v", callback=version_callback, is_eager=True),
    verbose: bool = typer.Option(False, "--verbose", help="Enable debug logging"),
):
    """DataForge — Raw CSV → Trusted Data Products"""
    config = settings.load_pipeline_config()
    log_level = "DEBUG" if verbose else config.logging.level
    setup_logging(level=log_level, log_file=config.logging.file)


@app.command()
def analyze(
    file: Path = typer.Argument(..., help="CSV file to analyze", exists=True, readable=True),
    sample: int = typer.Option(10000, "--sample", "-s", help="Sample size for profiling"),
    output: Path | None = typer.Option(None, "--output", "-o", help="Save profile as YAML"),
):
    """Analyze a CSV file — print comprehensive data profile."""
    with console.status("[bold cyan]Loading CSV...[/bold cyan]"):
        df = load_csv(file)

    with console.status("[bold cyan]Profiling data...[/bold cyan]"):
        profile = profile_dataframe(df, str(file), sample_size=sample)

    print_profile_summary(profile)
    print_column_table(profile)

    if output:
        save_profile(profile, output)


@app.command()
def run(
    file: Path | None = typer.Argument(None, help="CSV file to process", exists=True, readable=True),
    auto: bool = typer.Option(False, "--auto", help="Auto-approve all steps (CI mode)"),
    resume: str | None = typer.Option(None, "--resume", "-r", help="Resume from pipeline ID"),
    domain_override: str | None = typer.Option(None, "--domain", "-d", help="Override domain detection"),
):
    """Run the full pipeline on a CSV file."""
    config = settings.load_pipeline_config()

    if file is None and not resume:
        console.print("[red]Error: provide a CSV file or use --resume <pipeline_id>[/red]")
        raise typer.Exit(1)

    if resume:
        state_manager = StateManager(Path(config.approval.state_dir))
        state = state_manager.load(resume)
        if not state:
            console.print(f"[red]State not found: {resume}[/red]")
            raise typer.Exit(1)
        if state.current_stage == "completed":
            console.print(f"[green]Pipeline already completed: {resume}[/green]")
            raise typer.Exit(0)
        console.print(f"[yellow]Resuming pipeline: {resume} (last stage: {state.current_stage})[/yellow]")

    console.print(Panel.fit(
        f"[bold]DataForge Pipeline[/bold]\n"
        f"Input: {file}\n"
        f"Mode: {'Auto' if auto else 'Interactive'}\n"
        f"Domain: {domain_override or 'Auto-detect'}",
        title="🚀 Starting",
        border_style="cyan",
    ))

    # Initialize runner and execute pipeline
    runner = PipelineRunner(
        file_path=str(file) if not resume else "",
        domain_override=domain_override,
        auto_mode=auto,
        resume_id=resume,
    )

    state = runner.run()

    # Print summary
    profile = state.profile if isinstance(state.profile, dict) else {}
    domain_info = state.domain if isinstance(state.domain, dict) else {}
    quality_score = float(profile.get("quality_score", 0) or 0)

    stage_color = "green" if state.current_stage == "completed" else "red"
    console.print(Panel.fit(
        f"[bold]Pipeline {state.current_stage.upper()}[/bold]\n"
        f"Pipeline ID: {state.pipeline_id}\n"
        f"Input: {state.input_file}\n"
        f"Domain: {domain_info.get('name', '—')} (confidence: {domain_info.get('confidence', 0):.2f})\n"
        f"Quality Score: {quality_score:.1f}/100",
        title="✅ Result" if state.current_stage == "completed" else "❌ Failed",
        border_style=stage_color,
    ))

    if state.error:
        console.print(f"[red]Error: {state.error}[/red]")

    # List step results
    if state.step_results:
        table = Table(title="Step Results")
        table.add_column("Step", style="cyan")
        table.add_column("Status", style="yellow")
        table.add_column("Input Shape", style="dim")
        table.add_column("Output Shape", style="dim")
        table.add_column("Details", style="green")

        def fmt_shape(shape):
            if isinstance(shape, (list, tuple)) and len(shape) == 2:
                return f"{shape[0]}×{shape[1]}"
            return str(shape)

        for result in state.step_results:
            status = str(result.get("status", ""))
            status_str = "[green]completed[/green]" if status == "completed" else f"[red]{status}[/red]"
            table.add_row(
                result.get("step_type", result.get("name", "?")),
                status_str,
                fmt_shape(result.get("input_shape")),
                fmt_shape(result.get("output_shape")),
                (result.get("error") or result.get("message") or "")[:60],
            )

        console.print(table)

    # Show output files
    if state.current_stage == "completed":
        config = settings.load_pipeline_config()
        out_cfg = config.output
        console.print(
            f"\n[bold green]Outputs:[/bold green]\n"
            f"  • Dashboard:  {out_cfg.dashboard_dir}/\n"
            f"  • Frontend:   {out_cfg.frontend_dir}/\n"
            f"  • Reports:    {out_cfg.report_dir}/"
        )


@app.command()
def web(
    host: str = typer.Option("localhost", "--host", "-h", help="Bind address"),
    port: int = typer.Option(8501, "--port", "-p", help="Port to serve on"),
):
    """Launch the Streamlit web UI."""
    import subprocess
    import sys

    # Find project root (walk up from this file until pyproject.toml)
    project_root = Path(__file__).resolve()
    for parent in project_root.parents:
        if (parent / "pyproject.toml").exists():
            project_root = parent
            break
    else:
        project_root = Path.cwd()

    app_path = project_root / "web" / "app.py"
    if not app_path.exists():
        console.print(f"[red]Web app not found: {app_path}[/red]")
        raise typer.Exit(1)

    console.print(f"[cyan]Starting DataForge web UI at http://{host}:{port} ...[/cyan]")
    subprocess.run(
        [
            sys.executable, "-m", "streamlit", "run", str(app_path),
            "--server.address", host,
            "--server.port", str(port),
            "--server.headless", "true",
        ],
        cwd=project_root,
    )


@app.command("list-states")
def list_states():
    """List saved pipeline states."""
    config = settings.load_pipeline_config()
    state_manager = StateManager(Path(config.approval.state_dir))
    states = state_manager.list_states()

    if not states:
        console.print("[yellow]No saved states found[/yellow]")
        return

    table = Table(title="Saved Pipeline States")
    table.add_column("Pipeline ID", style="cyan")
    table.add_column("Created", style="dim")
    table.add_column("Input File")
    table.add_column("Stage", style="yellow")
    table.add_column("Steps Planned", justify="right")

    for s in states:
        table.add_row(
            s.pipeline_id,
            s.created_at[:19].replace("T", " "),
            s.input_file,
            s.current_stage,
            str(len(s.step_plans)),
        )

    console.print(table)


@app.command("delete-state")
def delete_state(pipeline_id: str = typer.Argument(..., help="Pipeline ID to delete")):
    """Delete a saved pipeline state."""
    config = settings.load_pipeline_config()
    state_manager = StateManager(Path(config.approval.state_dir))

    if state_manager.delete(pipeline_id):
        console.print(f"[green]Deleted: {pipeline_id}[/green]")
    else:
        console.print(f"[red]Not found: {pipeline_id}[/red]")


def print_profile_summary(profile: DataProfile):
    console.print(Panel.fit(
        f"[bold]{Path(profile.file_path).name}[/bold]\n"
        f"Rows: [cyan]{profile.rows:,}[/cyan]  "
        f"Columns: [cyan]{profile.columns}[/cyan]  "
        f"Memory: [cyan]{profile.memory_mb:.1f} MB[/cyan]  "
        f"Duplicates: [yellow]{profile.duplicate_rows:,} ({profile.duplicate_pct:.1f}%)[/yellow]\n"
        f"Quality Score: [bold {'green' if profile.quality_score >= 70 else 'yellow' if profile.quality_score >= 40 else 'red'}]{profile.quality_score:.1f}/100[/]",
        title="📊 Data Profile",
        border_style="blue",
    ))

    if profile.quality_issues:
        console.print("\n[bold yellow]⚠ Quality Issues:[/bold yellow]")
        for issue in profile.quality_issues:
            console.print(f"  • {issue}")


def print_column_table(profile: DataProfile):
    table = Table(title="Column Profiles", show_lines=True)
    table.add_column("Column", style="cyan", no_wrap=True)
    table.add_column("Type", style="dim")
    table.add_column("Inferred", style="magenta")
    table.add_column("Nulls", justify="right", style="red")
    table.add_column("Unique", justify="right")
    table.add_column("Stats", style="dim")
    table.add_column("Flags", style="yellow")

    for c in profile.columns_profile:
        stats_str = ""
        if c.inferred_type == "numeric":
            stats_str = f"μ={c.mean:.1f} σ={c.std:.1f} [{c.min:.1f}, {c.max:.1f}]"
        elif c.inferred_type == "categorical":
            stats_str = f"{c.unique_count} categories, H={c.entropy:.2f}"
        elif c.inferred_type == "datetime":
            stats_str = f"{c.date_range_days} days" if c.date_range_days else "—"

        flags = []
        if c.is_constant:
            flags.append("CONST")
        if c.is_unique:
            flags.append("UNIQUE")
        if c.is_primary_key_candidate:
            flags.append("PK?")
        if c.has_outliers:
            flags.append(f"OUTLIERS({c.outlier_pct:.1f}%)")

        table.add_row(
            c.name,
            c.dtype,
            c.inferred_type,
            f"{c.null_pct:.1f}%",
            f"{c.unique_pct:.1f}%",
            stats_str,
            ", ".join(flags) or "—",
        )

    console.print(table)


def save_profile(profile: DataProfile, output_path: Path):
    with open(output_path, "w") as f:
        yaml.safe_dump(profile_to_dict(profile), f, sort_keys=False)
    console.print(f"\n[green]Profile saved to {output_path}[/green]")


def profile_to_dict(profile: DataProfile) -> dict:
    import numpy as np
    def convert(v):
        if isinstance(v, (np.integer, np.floating)):
            return v.item()
        elif isinstance(v, np.ndarray):
            return v.tolist()
        elif isinstance(v, dict):
            return {k: convert(val) for k, val in v.items()}
        elif isinstance(v, list):
            return [convert(item) for item in v]
        return v
    return {
        "file_path": profile.file_path,
        "rows": profile.rows,
        "column_count": profile.columns,
        "memory_mb": convert(profile.memory_mb),
        "duplicate_rows": profile.duplicate_rows,
        "duplicate_pct": convert(profile.duplicate_pct),
        "quality_score": convert(profile.quality_score),
        "quality_issues": profile.quality_issues,
        "columns": [
            {k: convert(v) for k, v in asdict(c).items() if v is not None and v != [] and v != {}}
            for c in profile.columns_profile
        ],
        "correlations": convert(profile.correlations),
    }


if __name__ == "__main__":
    app()
