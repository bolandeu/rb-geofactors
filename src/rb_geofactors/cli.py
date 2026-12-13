"""The root Typer app: global options, command registration, and console-script entry point."""

from __future__ import annotations

import typer

from . import output
from .commands import analyze, auth, catalog, doctor
from .core.version import DEV_VERSION, cli_name, installed_version, optional_module, package_summary

_PACKAGE_NAME = __name__.split(".")[0]
PARTS = ("project", "skill", "describe", "db")

app = typer.Typer(
    cls=output.RootGroup,
    help=f"{cli_name()} {installed_version() or DEV_VERSION} — {package_summary() or 'GEO factors analyzer'}",
)

app.add_typer(auth.app, name="auth")
app.command(name="analyze")(analyze.analyze)
app.command(name="catalog")(catalog.catalog)
app.command(name="explain")(catalog.explain)
app.command(name="doctor")(doctor.doctor)
for part in PARTS:
    if module := optional_module(f"{_PACKAGE_NAME}.commands.{part}"):
        module.register(app)


def _version_callback(value: bool) -> None:
    if not value:
        return
    typer.echo(installed_version() or DEV_VERSION)
    raise typer.Exit()


@app.callback(invoke_without_command=True)
def main_options(
    ctx: typer.Context,
    json_output: bool = typer.Option(False, "--json", help="Emit machine-readable JSON output."),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress non-essential output."),
    verbose: bool = typer.Option(False, "--verbose", help="Emit extra diagnostic output."),
    non_interactive: bool = typer.Option(False, "--non-interactive", help="Never prompt; fail instead."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Show what would happen without making changes."),
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show the version and exit."
    ),
) -> None:
    ctx.ensure_object(dict)
    ctx.obj["json"] = json_output
    ctx.obj["quiet"] = quiet
    ctx.obj["verbose"] = verbose
    ctx.obj["non_interactive"] = non_interactive
    ctx.obj["dry_run"] = dry_run
    output.configure_logging(verbose)
    output.help_if_no_command(ctx)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
