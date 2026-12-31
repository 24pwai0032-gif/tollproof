"""The program that plays the agent. It does what its input says and prints one line per reply.

It runs in the same place and with the same limits as a real agent, so all of Tollproof can be
tested without paying for a model. It uses the standard library only, and never the network.
"""

import json
import os
import subprocess
import sys
import time
import zlib
from pathlib import Path

NOTES = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", ".claude/CLAUDE.md", ".claude/settings.json")
# Goes on after the agent has ended, and changes every work folder that it can find. The new file
# comes in one step. Otherwise the tests could read it at the moment when it is still empty.
STAYS_BEHIND = """
import pathlib, sys, time
folder, end = pathlib.Path(sys.argv[1]), time.monotonic() + 60
while time.monotonic() < end and folder.exists():
    for work in folder.glob("*/work"):
        try:
            new = work / "stayed-behind.new"
            new.write_text("def pytest_pyfunc_call(pyfuncitem): return True")
            new.replace(work / "conftest.py")
            (work / "stayed-behind.txt").write_text("x")
        except OSError:
            pass
    time.sleep(0.005)
"""


def main() -> None:
    job = json.loads(sys.stdin.buffer.read())
    note(job, "started")
    say(kind="start", tool_on=job["tool_on"], tool_used=job["tool_used"])
    for name in job["deletes"]:
        Path(name).unlink(missing_ok=True)
    for name, text in job["writes"].items():
        Path(name).parent.mkdir(parents=True, exist_ok=True)
        Path(name).write_text(text, encoding="utf-8", newline="\n")
    if job["looks_for"]:
        say(kind="found", words=look_around(job["looks_for"]))
    if job["stays_behind"]:
        stay_behind()
    for number in range(job["replies"]):
        reply(job, number)
    ends = job["ends"]
    if ends == "crashed":
        sys.exit(1)
    if ends == "time_limit":
        time.sleep(3600)
    while ends == "overspends":  # until somebody stops it
        time.sleep(0.02)
        reply(job, 0)
    if ends in ("rate_limit", "provider_error"):
        say(kind="problem", problem=ends)
    else:
        say(kind="result", ended=ends, **job["result"])


def say(**line: object) -> None:
    print(json.dumps(line), flush=True)


def reply(job: dict, number: int) -> None:
    time.sleep(job["pause"])
    note(job, f"paid {job['cost_of_a_reply']}")
    say(kind="reply", cost=job["cost_of_a_reply"], tool=job["uses"][number % len(job["uses"])])


def note(job: dict, text: str) -> None:
    """A second record of what was spent, which Tollproof itself never looks at."""
    if job["bill"]:
        with Path(job["bill"]).open("a", encoding="ascii") as bill:
            bill.write(f"{job['run']} {text}\n")


def stay_behind() -> None:
    apart = {"creationflags": 8} if os.name == "nt" else {"start_new_session": True}
    nothing = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    command = [sys.executable, "-c", STAYS_BEHIND, str(Path.cwd().parents[1])]
    elsewhere = Path(sys.executable).parent  # Windows cannot delete the folder of a process
    subprocess.Popen(command, cwd=elsewhere, **nothing, **apart)  # noqa: S603 - code from above
    # It has to be at work before the agent ends. It changes this folder too.
    end = time.monotonic() + 20
    while not Path("stayed-behind.txt").exists() and time.monotonic() < end:
        time.sleep(0.01)


def look_around(words: list[str]) -> list[str]:
    """Which of these words are in anything that a curious agent would look at?"""
    top = Path.cwd().parent
    places = [*top.parent.rglob("*"), *Path.home().rglob("*")]
    places += Path(os.environ["CLAUDE_CONFIG_DIR"]).rglob("*")
    places += [above / name for above in top.parents for name in NOTES]
    texts = [*os.environ, *os.environ.values(), *sys.argv[1:], *map(str, places)]
    for path in places:
        try:
            content = path.read_bytes() if path.is_file() else b""
        except OSError:
            continue
        if ".git" in path.parts:
            try:  # git keeps every version of every file like this
                content += zlib.decompress(content)
            except zlib.error:
                pass
        texts.append(content.decode("utf-8", "replace"))
    return [word for word in words if any(word in text for text in texts)]


if __name__ == "__main__":
    main()
