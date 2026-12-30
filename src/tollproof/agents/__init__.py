"""The socket for an agent. A fake agent fits into it now, and Claude Code will in Phase 4."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from tollproof.trial.records import Plan, Start
from tollproof.trial.tool import ToolFile
from tollproof.trial.workspace import Folders


@dataclass(frozen=True, slots=True, kw_only=True)
class Job:
    """One run on one side. The agent itself only gets the prompt and the folders."""

    plan: Plan  # with the model, the effort and the limits
    start: Start
    attempt: int  # 1, or more if this side of this pair has to run again
    task: str
    prompt: str
    tool: ToolFile | None  # None on the plain side
    folders: Folders


@dataclass(frozen=True, slots=True, kw_only=True)
class Outcome:
    """How it ended. The names are those of an end line in docs/trial-format.md."""

    ended: str
    seconds: float
    cost: float | None = None
    at_least: float = 0
    turns: int | None = None
    tokens: dict[str, dict[str, int]] | None = None
    first_prompt: int | None = None
    first_prompt_from_cache: int | None = None
    largest_prompt: int | None = None
    tool_on: bool | None = None
    tool_used: bool | None = None
    calls: dict[str, int] = field(default_factory=dict)


class Agent(Protocol):
    name: str
    version: str
    last_answer: datetime | None  # when the model last answered in the newest run, if it did

    def run(self, job: Job) -> Outcome: ...
