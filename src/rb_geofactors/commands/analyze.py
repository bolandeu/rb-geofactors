"""The `analyze` command: evaluate measurable GEO factors of a page (and optional neighbor bundles)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import typer
from rich.table import Table

from .. import output
from ..core.analysis import analyze as run_analyze
from ..core.errors import InvalidArguments


def _load_json_file(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise InvalidArguments(f"{label} file does not exist: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise InvalidArguments(f"{label} file is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise InvalidArguments(f"{label} JSON must be an object")
    return data


def _render_report(report: dict[str, Any]) -> None:
    summary = report["summary"]
    share = f"{summary['share'] * 100:.1f}%" if summary["share"] is not None else "n/a"
    output.human.echo(
        f"GEO Score ({report['mode']}): {share} "
        f"(present={summary['present']}, missing={summary['missing']}, unchecked={summary['unchecked']})"
    )

    table = Table(title="GEO Groups")
    table.add_column("Group")
    table.add_column("Present", justify="right")
    table.add_column("Missing", justify="right")
    table.add_column("Unchecked", justify="right")
    table.add_column("Share", justify="right")
    for grp in report["groups"]:
        g_share = f"{grp['share'] * 100:.1f}%" if grp["share"] is not None else "n/a"
        table.add_row(grp["group"], str(grp["present"]), str(grp["missing"]), str(grp["unchecked"]), g_share)
    output.human.console.print(table)

    combined = report.get("combined_summary", {})
    if len(combined.get("sources", [])) > 1:
        c_share = f"{combined['share'] * 100:.1f}%" if combined.get("share") is not None else "n/a"
        output.human.echo(f"Combined GEO Score ({', '.join(combined['sources'])}): {c_share}")

    recs = report.get("recommendations", [])
    if recs:
        output.human.echo("\nTop recommendations:")
        for rec in recs[:5]:
            output.human.echo(f"  - [{rec['weight']}] {rec['name']}: {rec['how_to_fix']}")


@output.guard
def analyze(
    ctx: typer.Context,
    file: Path | None = typer.Option(None, "--file", "-f", help="Path to an HTML or Markdown/text file to analyze."),
    html: str | None = typer.Option(None, "--html", help="Inline HTML string to analyze."),
    text: str | None = typer.Option(None, "--text", help="Inline Markdown or plain text to analyze."),
    url: str | None = typer.Option(None, "--url", "-u", help="Canonical URL of the page (used for domain/brand checks)."),
    groups: list[str] | None = typer.Option(None, "--groups", "-g", help="Limit analysis to specific group slugs/names."),
    onpage: Path | None = typer.Option(None, "--onpage", help="Path to an rb-onpage JSON report to aggregate."),
    comm: Path | None = typer.Option(None, "--comm", help="Path to an rb-commfactors JSON report to aggregate."),
    competitor: list[Path] | None = typer.Option(None, "--competitor", help="Competitor text/HTML file (repeatable)."),
    prompts_dir: Path | None = typer.Option(None, "--prompts-dir", help="Directory with custom prompt overrides."),
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Analyze a page for measurable GEO factors and optionally combine with rb-onpage/rb-commfactors reports.

    Runs deterministic checks (`auto` and mechanical `auto+llm` hints) offline with zero network calls;
    pass `--onpage` and/or `--comm` JSON reports to compute a unified GEO score without duplicating checks.

    Example: {cli} analyze --file page.html --json
    """
    onpage_data = _load_json_file(onpage, "--onpage") if onpage is not None else None
    comm_data = _load_json_file(comm, "--comm") if comm is not None else None
    competitors_text: list[str] | None = None
    if competitor:
        competitors_text = []
        for comp_path in competitor:
            if not comp_path.is_file():
                raise InvalidArguments(f"competitor file does not exist: {comp_path}")
            competitors_text.append(comp_path.read_text(encoding="utf-8"))

    report = run_analyze(
        html=html,
        text=text,
        file=file,
        url=url,
        groups=groups,
        auto_only=True,
        competitors=competitors_text,
        onpage_report=onpage_data,
        comm_report=comm_data,
        prompts_dir=prompts_dir,
    )
    output.emit_success(ctx, report, render_human=_render_report)
