"""Runs the expected tests of one task and reports the ones that passed.

Tollproof starts this file as a program, with `python -I`. The project was written by an agent. So
it is the last place where Python looks for a module, and only lines with our secret word count.
This makes cheating hard, not impossible: the tests and the agent's code share one process.
"""

import json
import os
import sys
from pathlib import Path


def main() -> None:
    job = json.load(sys.stdin)
    word, wanted = job["word"], {name: number for number, name in enumerate(job["expected"])}
    # Only we write to the real output. Whatever the tests print goes nowhere.
    output = os.fdopen(os.dup(1), "w", encoding="ascii")
    os.dup2(os.open(os.devnull, os.O_WRONLY), 1)

    import pytest  # before anything of the project can be found

    project = Path.cwd().resolve()
    sys.path.append(str(project))
    ran: set[str] = set()
    not_passed: set[str] = set()

    class Watch:
        def project_comes_last(self) -> None:
            """Settings of a task such as `pythonpath` put a folder of the project first."""
            inside = [path for path in sys.path if Path(path).resolve().is_relative_to(project)]
            sys.path[:] = [path for path in sys.path if path not in inside] + inside

        def pytest_load_initial_conftests(self) -> None:
            self.project_comes_last()

        def pytest_collection(self) -> None:
            self.project_comes_last()

        @pytest.hookimpl(tryfirst=True)
        def pytest_collection_modifyitems(self, items: list) -> None:
            items[:] = [item for item in items if item.nodeid in wanted]

        def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
            if report.outcome != "passed":  # failed or skipped, also in its setup or teardown
                not_passed.add(report.nodeid)
            elif report.when == "call":
                ran.add(report.nodeid)
            if report.when == "teardown" and report.nodeid in ran - not_passed:
                output.write(f"{word} {wanted[report.nodeid]}\n")
                output.flush()

    pytest.main(
        [
            "--import-mode=importlib",
            f"--rootdir={project}",
            f"--confcutdir={project}",
            "--continue-on-collection-errors",
            "--tb=no",
            "-pno:cacheprovider",
            *dict.fromkeys(name.split("::")[0] for name in wanted),
        ],
        plugins=[Watch()],
    )


if __name__ == "__main__":
    main()
