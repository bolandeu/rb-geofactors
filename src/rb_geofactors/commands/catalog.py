"""The `catalog` and `explain` commands: expose self-documenting GEO factor metadata for tools, agents, and humans."""

from __future__ import annotations

from typing import Any

import typer
from rich.table import Table

from .. import output
from ..core.catalog import catalog as get_catalog
from ..core.catalog import catalog_markdown, factor
from ..core.errors import InvalidArguments


def _render_catalog_table(data: dict[str, Any]) -> None:
    table = Table(title=f"GEO Factors Catalog ({len(data['factors'])} factors)")
    table.add_column("Key")
    table.add_column("Group")
    table.add_column("Type")
    table.add_column("Weight", justify="right")
    table.add_column("Name")
    for item in data["factors"]:
        table.add_row(item["key"], item["group_slug"], item["type"], str(item["weight"]), item["name"])
    output.human.console.print(table)


def _render_factor_detail(item: dict[str, Any]) -> None:
    output.human.echo(f"{item['key']} — {item['name']}")
    output.human.echo(f"Group:  {item['group']} ({item['group_slug']})")
    output.human.echo(f"Type:   {item['type']} | Weight: {item['weight']}")
    output.human.echo(f"What:   {item['description']}")
    output.human.echo(f"Why:    {item['why']}")
    output.human.echo(f"Fix:    {item['how_to_fix']}")
    output.human.echo(f"Checks: {item['evidence']}")


@output.guard
def catalog(
    ctx: typer.Context,
    groups: list[str] | None = typer.Option(None, "--groups", "-g", help="Filter by group name or slug."),
    types: list[str] | None = typer.Option(None, "--type", "-t", help="Filter by factor type: auto, auto+llm, llm."),
    markdown: bool = typer.Option(False, "--markdown", help="Render the catalog as Markdown reference documentation."),
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """List the self-documenting GEO factor catalog with descriptions, rationale, and fix guidance.

    Every factor ships with `description`, `why`, `how_to_fix`, and `evidence` so downstream tools,
    AI agents, and SaaS dashboards can consume the specification directly.

    Example: {cli} catalog --json
    """
    data = get_catalog(groups=groups, types=types)
    if markdown and not (ctx.obj or {}).get("json"):
        output.human.echo(catalog_markdown(groups=groups, types=types).rstrip())
        return
    output.emit_success(ctx, data, render_human=_render_catalog_table)


@output.guard
def explain(
    ctx: typer.Context,
    key: str = typer.Argument(..., help="Stable factor key (e.g. answer_units_structure)."),
    json_output: bool = output.JsonOption,
    quiet: bool = output.QuietOption,
) -> None:
    """Show full documentation for a single GEO factor: what it measures, why it matters, and how to fix it.

    Example: {cli} explain answer_units_structure --json
    """
    try:
        item = factor(key)
    except KeyError as exc:
        raise InvalidArguments(str(exc)) from exc
    output.emit_success(ctx, item, render_human=_render_factor_detail)
