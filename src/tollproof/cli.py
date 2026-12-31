"""The `tollproof` command. Each build phase adds its own subcommand."""

import gc
import os
import sys
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from tollproof.report import terminal
from tollproof.scan import scan

# Typer's own error screen prints the values of variables, and those can hold text from a log.
app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)
trial = typer.Typer(no_args_is_help=True, pretty_exceptions_enable=False)
app.add_typer(trial, name="trial", help="Does a token saver save you money? Run a fair test.")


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


@contextmanager
def _without_private_text(what_is_left: str) -> Iterator[None]:
    """The message of an error can hold text from a log or a task. So only say where it was."""
    try:
        yield
    except (typer.Exit, typer.Abort):
        raise
    except Exception as error:
        ours = Path(__file__).parent
        frames = [(Path(f.filename), f.lineno) for f in traceback.extract_tb(error.__traceback__)]
        path, line = [frame for frame in frames if frame[0].is_relative_to(ours)][-1]
        place = f"{path.relative_to(ours).as_posix()} line {line}"
        whose = "a bug in Tollproof"
        if isinstance(error, OSError) and error.errno:
            place += f" ({os.strerror(error.errno)})"  # its own text can hold a path
            whose += ", or a problem of this computer"
        typer.echo(f"Tollproof stopped: {type(error).__name__} in {place}.", err=True)
        typer.echo(f"That is {whose}. {what_is_left}", err=True)
        raise typer.Exit(3) from None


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
    with _without_private_text("Nothing was saved or changed."):
        text, problem = _scan(days, show, as_json)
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


# --- Trials. The code for them is only loaded when it is needed, so that `scan` starts fast.


class Tasks(StrEnum):
    starter = "starter"
    own = "own"


class AgentName(StrEnum):
    claude_code = "claude-code"
    fake = "fake"


WhichTrial = Annotated[
    str | None, typer.Argument(metavar="[TRIAL]", help="Its name. Without one: the newest trial.")
]


@contextmanager
def _trial_command(what_is_left: str = "") -> Iterator[None]:
    from tollproof.trial.records import Refused

    with _without_private_text(what_is_left):
        try:
            yield
        except Refused as problem:
            text = f"{problem}.".encode("ascii", "backslashreplace").decode()
            typer.echo(text, err=True)
            raise typer.Exit(1) from None


@trial.command("run")
def run_command(
    tool: Annotated[
        list[Path],
        typer.Option(help="The tool file. Give it more than once to test several tools."),
    ],
    tasks: Annotated[
        Tasks | None,
        typer.Option(help="The tasks that come with Tollproof, or your own in .tollproof/tasks."),
    ] = None,
    pairs: Annotated[
        int, typer.Option(min=1, max=1000, help="Runs with the tool, and as many without it.")
    ] = 10,
    claim: Annotated[
        float | None, typer.Option(help="Does it save this many percent? For example 60.")
    ] = None,
    limit: Annotated[
        float, typer.Option(min=0.01, help="The most that one run may cost, in dollars.")
    ] = 0.5,
    minutes: Annotated[float, typer.Option(min=0.01, help="The most time for one run.")] = 10,
    turns: Annotated[int, typer.Option(min=1, help="The most turns in one run.")] = 50,
    budget: Annotated[
        float | None,
        typer.Option(
            min=0.01,
            help="The cap for the whole trial, in dollars. Without it: enough for every run and "
            "one warm-up for each side at their limit.",
        ),
    ] = None,
    seed: Annotated[
        int | None, typer.Option(min=0, help="Decides the order. Without it: a random one.")
    ] = None,
    agent: Annotated[AgentName, typer.Option(help="`fake` costs nothing.")] = AgentName.claude_code,
    fake: Annotated[
        Path | None, typer.Option(metavar="FILE", help="What the fake agent should do.")
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", help="Do not ask before it starts.")] = False,
) -> None:
    """Runs your agent with and without a tool on the same tasks, and gives a verdict."""
    with _trial_command("What ran so far is saved. `trial resume` goes on."):
        from tollproof.trial import commands

        finished = commands.run(
            tools=tool,
            tasks_from=tasks and tasks.value,
            pairs=pairs,
            claim=claim,
            limit_dollars=limit,
            limit_minutes=minutes,
            limit_turns=turns,
            budget=budget,
            seed=seed,
            agent=agent.value,
            fake=fake,
            yes=yes,
        )
        if not finished:
            raise typer.Exit(1)


@trial.command("resume")
def resume_command(
    trial: WhichTrial = None,
    budget: Annotated[
        float | None, typer.Option(min=0.01, help="A higher cap for the whole trial, in dollars.")
    ] = None,
) -> None:
    """Goes on with a trial that was stopped."""
    with _trial_command("What ran so far is saved. `trial resume` goes on."):
        from tollproof.trial import commands

        if not commands.resume(trial, budget):
            raise typer.Exit(1)


@trial.command("show")
def show_command(
    trial: WhichTrial = None,
    as_json: Annotated[
        bool, typer.Option("--json", help="Everything that can be shared, without private names.")
    ] = False,
) -> None:
    """Prints the result of a trial again. It also works while the trial is running."""
    with _trial_command():
        from tollproof.trial import commands

        commands.show(trial, as_json)


@trial.command("check")
def check_command(
    folders: Annotated[
        list[Path], typer.Argument(metavar="FOLDER...", help="The folder of each task.")
    ],
) -> None:
    """Checks tasks: the expected tests have to pass with the solution, and not without it."""
    with _trial_command():
        from tollproof.trial import commands

        if not commands.check(folders):
            raise typer.Exit(1)
