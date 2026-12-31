"""The 10 tasks that come with Tollproof."""

from pathlib import Path

import pytest

from tollproof.trial.grading import check_task
from tollproof.trial.task import read_task, starter_tasks
from tollproof.trial.workspace import Workplace

OURS = Path(__file__).parents[1] / "starter_tasks"
TASKS = sorted(path for path in OURS.iterdir() if path.is_dir())


def test_a_trial_finds_all_ten() -> None:
    """`tests/try_install.py` checks the same for the package."""
    assert starter_tasks() == OURS
    assert len(TASKS) == 10


@pytest.mark.parametrize("folder", TASKS, ids=lambda folder: folder.name)
def test_a_starter_task_is_good(folder: Path, outside: Path) -> None:
    """Its tests fail without the solution and pass with it, three times in a row."""
    with Workplace("starter") as place:
        check_task(read_task(folder), place)
