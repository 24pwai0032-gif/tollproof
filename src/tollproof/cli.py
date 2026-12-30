"""The `tollproof` command. Each build phase adds its own subcommand."""

import gc
import os
import sys
import traceback
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from tollproof.report import terminal
from tollproof.scan import scan

# Typer's own error screen prints the values of variables, and those can hold text from a log.
app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)


def _print_version(wanted: bool) -> None:
    if wanted:
        typer.echo(f"tollproof {version('tollproof')}")
        raise typer.Exit()


@app.callback()
def main(
    show_version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_print_version, is_eager=True, help="Show the version and exit."
        ),
    ] = False,
) -> None:
    """Could a token saver save you money? Find out from your own Claude Code logs."""


@app.command("scan")
def scan_command(
    days: Annotated[int, typer.Option(min=1, max=3650, help="How many days to look back.")] = 30,
    show: Annotated[
        int | None,
        typer.Option(
            min=1,
            metavar="NUMBER",
            help=f"List the {terminal.MOST_ROWS} most expensive times of one leak. "
            "Add --json to see them all.",
        ),
    ] = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the numbers as JSON, without private names.")
    ] = False,
) -> None:
    """Shows where your Claude Code spend goes, and the most a token saver could save you.

    Reads your own logs. Saves nothing, sends nothing, and never shows text from a log.
    """
    if sys.stderr.isatty():
        typer.echo("Reading your Claude Code logs...", err=True)
    try:
        text, problem = _scan(days, show, as_json)
    except Exception as error:
        # The message of an error can hold text from a log. So only say where it happened.
        ours = Path(__file__).parent
        frames = [(Path(f.filename), f.lineno) for f in traceback.extract_tb(error.__traceback__)]
        path, line = [frame for frame in frames if frame[0].is_relative_to(ours)][-1]
        place = f"{path.relative_to(ours).as_posix()} line {line}"
        typer.echo(f"Tollproof stopped: {type(error).__name__} in {place}.", err=True)
        typer.echo("That is a bug in Tollproof. Nothing was saved or changed.", err=True)
        raise typer.Exit(3) from None
    if text:
        # Not every output can hold every character. A log must never turn that into an error.
        typer.echo(text.encode("ascii", "backslashreplace").decode())
    if problem:
        typer.echo(problem, err=True)
        raise typer.Exit(1)


def _scan(days: int, show: int | None, as_json: bool) -> tuple[str, str]:
    """What to print, and what went wrong."""
    config = os.environ.get("CLAUDE_CONFIG_DIR")
    projects = (Path(config) if config else Path.home() / ".claude") / "projects"
    gc.disable()  # looking for garbage takes a fifth of the time, and there is almost none
    try:
        found = scan(projects, days)
    finally:
        gc.enable()

    leaks = len(terminal.leak_rows(found))
    problem = ""
    if not found.replies:
        folder = "CLAUDE_CONFIG_DIR" if config else "~/.claude"
        problem = f"No replies from the last {days} days in the Claude Code logs of {folder}."
        problem = "\n".join([problem, *terminal.notes(found)])
    elif show and show > leaks:
        problem = f"There is no leak {show}. This scan found {leaks}."
    if problem:
        return terminal.as_json(found) if as_json else "", problem
    if as_json:
        return terminal.as_json(found, show), ""
    return terminal.leak_details(found, show) if show else terminal.report(found), ""
