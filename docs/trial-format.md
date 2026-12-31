# The files of a trial

Claude Code and Astra both build on this format. `docs/METHOD.md` has the rules for the numbers. This file only says where each number is written down.

**For all of these files**
- Every field is named here. A file with any other field is refused, and so is one where a field is missing.
- Text is UTF-8. What people write is TOML, what Tollproof writes is JSON.
- Times are UTC, such as `2026-12-30T15:30:12.345Z`.
- Dollars, minutes and seconds are numbers of 0 or more. Counts are whole numbers. If a number is not 0, it has to be at least 0.000000001 and under 1,000,000,000,000,000. `null` means that we do not know it, or that it does not apply.
- Percentages are in percent: `-4.2` means 4.2% less. Nothing in a file is rounded.
- The five kinds of **tokens** always have these names: `input`, `output`, `cache_read`, `cache_write_5m` and `cache_write_1h`. `input` leaves out what came from the cache or was written to it.

## 1. Where everything is

```
.tollproof/                     in the folder where the user started Tollproof. Git ignores it
  tasks/<task>/                 tasks from the user's own git history
  trials/<trial>/
    plan.json                   section 4. Written once, before the first run
    runs.jsonl                  section 5. A line before each run, and one after it
    provider.json               section 6. Only if the user filled it in
    tools/1.toml                a copy of each tool file, in the order of the plan
    fake.toml                   only with the fake agent: what it was told to do
    lock                        empty. Held while the trial is running
```

- The task files hold code, the tool files hold install commands, and `fake.toml` can hold both. The other files hold no code, no prompts, no commands and no paths.
- The agent works in another place, outside the user's home folder. Those folders are deleted after each run. What a killed trial left there is deleted when that trial goes on.
- `tollproof trial show` reads a trial and prints the result. With `--json` it prints what can be shared, see section 7.

## 2. A task

One folder. Its name is the name of the task: 1 to 40 characters, only `a` to `z`, `0` to `9` and `-`, and no `-` at the start.

```
empty-basket/
  task.toml
  start/                        the project as the agent gets it
    basket.py
    tests/test_basket.py
  grader/                       the hidden tests, put in after the agent is done
    tests/test_empty.py
  solution/                     the real fix: files that replace the ones in start/
    basket.py
```

`task.toml`:

```toml
prompt = """
`total([])` crashes. The total of an empty basket should be 0. Please fix it.
"""
expected = [
    "tests/test_basket.py::test_two_items",
    "tests/test_empty.py::TestEmpty::test_total_is_zero",
]
controlled = []
```

| Field | What it holds |
|---|---|
| `prompt` | What the agent is asked to do. It must not give the fix away |
| `expected` | Every test that must run and pass, at least one. Each file in this list has to be in `start/` or `grader/` |
| `controlled` | More files or folders whose changes are thrown away, such as `node_modules`. Mostly empty |

- **The names of the tests** are the ones that `python -m pytest --rootdir=. --collect-only -q` prints in a folder with `start/` and `grader/` on top of it.
- **The agent gets** a copy of `start/` with its own git history of one commit, and the prompt. It never gets `grader/`, `solution/` or `task.toml`. Tollproof adds to every prompt that hidden tests will check the work, and which files are thrown away.
- **Before grading** Tollproof makes a new folder. It copies in what the agent left, but no links, no `.git`, and nothing that Python or pytest keep by themselves (`__pycache__`, `*.pyc`, `.pytest_cache`). Then it puts every controlled file back to how it was in `start/`, or removes it if it was not there. At the end it puts the files of `grader/` on top.
- **Always controlled,** without a line in the list: every file in `grader/`, every file named in `expected`, and every `conftest.py`, `pytest.toml`, `.pytest.toml`, `pytest.ini`, `.pytest.ini`, `pyproject.toml`, `tox.ini` and `setup.cfg`, in any folder. Upper and lower case do not matter here.
- **The tests run** with pytest, in the top folder of that copy, with Tollproof's own Python. They have 5 minutes together. The project folder is the last place where Python looks for a module, so a file of the agent cannot replace pytest or a part of Python. That also means that no module of the project may be called like one of those.
- **Solved** means that every expected test ran and passed. Skipped is not passed. Other tests do not matter.
- **A good task:** at least one expected test fails with `start/`, and all of them pass with `solution/` on top, three times in a row. `tollproof trial check <folder>` tests that, also for several folders at once.
- No links, no `.git` folder and nothing that needs the internet.

This format is for Python and pytest. Phase 6 adds what other languages need.

## 3. A tool file

`docs/METHOD.md` section 6 has an example. All fields are needed, so that nobody forgets one. Only `[claim]` can be left out.

| Field | What it holds |
|---|---|
| `name` | 1 to 60 characters that can be printed. Not `plain`, because that is the name of the other side |
| `version` | The exact version: letters, digits and `. + - _`, with at least one digit. Never `latest` |
| `kind` | `plugin`, `hook`, `mcp`, `proxy`, `instructions` or `setting` |
| `touches` | The parts of the spend that it shrinks, by their names in `docs/METHOD.md` section 3 |
| `changes` | What it sets differently on purpose: `effort`, `model`, `tools`, or nothing |
| `spends_elsewhere` | `true` if it pays for anything itself |
| `install` | A list of commands. Each command is a list of words |
| `[claim]` `says` | The author's own words, up to 200 characters |
| `[claim]` `source` | Where they say it |
| `[claim]` `percent`, `of` | The saving in percent, over 0 and up to 100, and `cost` or `output_tokens`. Leave out both if the claim is about anything else. Then it is not checked |

## 4. The plan: `plan.json`

Everything that is fixed before the first run. It never changes after that.

```json
{
  "format": 1,
  "trial": "20261230-153012-4f2a",
  "created": "2026-12-30T15:30:12.000Z",
  "tollproof": "0.1.0",
  "system": "Linux",
  "mode": "protected",
  "agent": "claude-code",
  "agent_version": "2.1.358",
  "model": "claude-haiku-5-5",
  "effort": "medium",
  "cache_minutes": 5,
  "limit_dollars": 0.5,
  "limit_minutes": 10,
  "limit_turns": 50,
  "budget_dollars": 11.0,
  "seed": 2894417063,
  "tasks_from": "starter",
  "tasks": {
    "empty-basket": "8c1f6f4be0a8f9a1f5d0c2f7f1f6f0c3a0b7d9c4e2b1a6958c7d3e5f4a2b1c0d"
  },
  "tools": [
    {
      "name": "some-token-saver",
      "version": "1.4.0",
      "kind": "hook",
      "touches": ["command_output"],
      "changes": [],
      "spends_elsewhere": false,
      "claim": {"says": "60% lower cost", "source": "https://example.com", "percent": 60, "of": "cost"},
      "hash": "1b2c3d4e5f60718293a4b5c6d7e8f9011b2c3d4e5f60718293a4b5c6d7e8f901"
    }
  ],
  "pairs": [
    {"task": "empty-basket", "order": ["some-token-saver", "plain"]}
  ]
}
```

| Field | What it holds |
|---|---|
| `format` | The version of this document, now 1 |
| `trial` | The ID: the date, the time and 4 random hex digits |
| `created` | When the plan was made |
| `tollproof`, `system` | The version of Tollproof, and `Windows`, `macOS` or `Linux`. The trial only goes on with the same ones |
| `mode` | `protected`, `unprotected`, `control` for our own controls without a container, or `fake`. See `docs/SECURITY.md` section 2 |
| `agent`, `agent_version` | `claude-code` or `fake`, and its exact version |
| `model`, `effort` | The exact model ID. `low`, `medium`, `high`, `xhigh`, `max`, or `null` if the model has none |
| `cache_minutes` | How long the cache lasts: 5 or 60 |
| `limit_dollars`, `limit_minutes`, `limit_turns` | The limits of one run, all over 0 |
| `budget_dollars` | The cap for the whole trial |
| `seed` | The random seed for the order, a whole number |
| `tasks_from` | `starter` for the tasks that come with Tollproof, `own` for all others |
| `tasks` | Every task of this trial, with a SHA-256 hash of its folder. A changed task stops the trial. In made-up trials any 64 hex digits will do |
| `tools` | 1 to 9 tools with different names. Without `install`, and with a SHA-256 hash of the tool file |
| `claim` | `null` if there is none. `says` and `source` are `null` if the user asked with `--claim`. `percent` and `of` are `null` if the claim cannot be checked |
| `pairs` | In the order in which they run. The first one is pair 1. `task` is one of `tasks`, and `order` has every side exactly once: `plain` and the name of each tool. Every task has at least one pair |

With several tools, a pair is a block: plain and every tool, once each.

## 5. The runs: `runs.jsonl`

One line before a run starts, and one after it ended. Lines are only added. There is never more than one run at a time, so a start line only comes after every earlier run has its end line.

```json
{"line": "start", "run": 1, "kind": "warm-up", "pair": null, "side": "some-token-saver", "at": "2026-12-30T15:30:15.120Z"}
{"line": "end", "run": 1, "ended": "finished", "at": "2026-12-30T15:30:21.480Z", "seconds": 6.36, "cost": 0.00210956, "at_least": 0.0021, "turns": 1, "tokens": {"claude-haiku-5-5": {"input": 4, "output": 12, "cache_read": 15416, "cache_write_5m": 15592, "cache_write_1h": 0}}, "first_prompt": 31012, "first_prompt_from_cache": 15416, "largest_prompt": 31012, "tool_on": true, "tool_used": false, "tests_expected": null, "tests_passed": null, "calls": {}}
{"line": "start", "run": 2, "kind": "run", "pair": 1, "side": "some-token-saver", "at": "2026-12-30T15:30:21.600Z"}
{"line": "end", "run": 2, "ended": "finished", "at": "2026-12-30T15:31:07.900Z", "seconds": 46.3, "cost": 0.011196, "at_least": 0.0109, "turns": 9, "tokens": {"claude-haiku-5-5": {"input": 30, "output": 2790, "cache_read": 331800, "cache_write_5m": 51840, "cache_write_1h": 0}}, "first_prompt": 31090, "first_prompt_from_cache": 31008, "largest_prompt": 52100, "tool_on": true, "tool_used": true, "tests_expected": 2, "tests_passed": 2, "calls": {"Bash": 4, "Edit": 1, "Read": 3}}
{"line": "budget", "at": "2026-12-30T16:02:00.000Z", "dollars": 14.0}
```

**A start line** has `run`, which counts up from 1, `kind`, which is `run` or `warm-up`, and `side`. A warm-up belongs to no pair, so its `pair` is `null`.

**A budget line** gives the trial a higher cap from there on. The user can do that when the trial goes on after a stop.

**An end line** belongs to the run that started last:

| Field | What it holds |
|---|---|
| `ended` | How the run ended, see below |
| `at`, `seconds` | When the agent stopped, and how long it ran. Without the time for grading |
| `cost` | The cost that the agent reported at the end, over 0. `null` if it is missing |
| `at_least` | What the live lines of the run add up to, 0 if there were none |
| `turns` | Its number of turns, or `null` |
| `tokens` | The five kinds of tokens for each model. `null` if there was no final result |
| `first_prompt`, `first_prompt_from_cache` | The tokens in the first prompt, over 0, and how many of them came from the cache. Both or neither can be `null` |
| `largest_prompt` | The tokens in the largest prompt, or `null` |
| `tool_on` | Was the tool really on? `null` means that we could not tell, which counts as not on. Always `null` for `plain` |
| `tool_used` | Was it used? `null` if that cannot be shown. Always `null` for `plain` |
| `tests_expected`, `tests_passed` | How many tests the task expects, and how many of those ran and passed. Both `null` if the run was not graded |
| `calls` | How often the agent called each of its tools. Tools with a private name are `MCP tool` or `another tool` |

| `ended` | What happened | What it means |
|---|---|---|
| `finished` | The agent said that it was done | A result. It is graded |
| `turn_limit`, `time_limit`, `spending_limit` | It hit a limit | A result. It is graded |
| `crashed` | The agent stopped by itself before it was done | A result. It is graded |
| `rate_limit`, `provider_error` | The provider refused or failed | No result. Not graded, run again |
| `not_started` | The agent or its container did not start | No result. Not graded, run again |
| `lost` | Tollproof was stopped before it could save the result | No result. Not graded, run again |

A lost run has no numbers: everything after `ended` is `null`, except `at_least`, which is 0, and `calls`, which is `{}`. Tollproof writes that line when the trial goes on. Until then the run has no end line, and that means the same.

**Which run counts**
- The runs follow the plan: pair by pair, and in each pair side by side in its `order`.
- If a run has no result, the same side of the same pair runs again right away. There are at most three runs for it.
- That side is done when a run has a result, or after its third run. **The last run is the one that counts.** The earlier ones are repeats: they cost money, but they are not in the result.
- A run is solved if it was graded and `tests_passed` is as high as `tests_expected`. So a third run without a result is not solved.
- Warm-ups can be anywhere between two runs. They cost money, but they never count.

**What a run costs**

| The run | At least | At most |
|---|---|---|
| Has a `cost` | `cost` | `cost` |
| Has no `cost` | `at_least` | `limit_dollars`, or `at_least` if that is more |
| Has no end line yet | 0 | `limit_dollars` |

The budget counts the most that each run can cost. A new run may only start if all of that and its own `limit_dollars` fit under the cap.

## 6. What the provider counted: `provider.json`

The tokens of each side's key, from the provider's usage page. Every side has to be there. `docs/METHOD.md` section 7 says how they are compared.

```json
{
  "plain": {"claude-haiku-5-5": {"input": 310, "output": 28100, "cache_read": 3401200, "cache_write_5m": 520300, "cache_write_1h": 0}},
  "some-token-saver": {"claude-haiku-5-5": {"input": 295, "output": 27650, "cache_read": 3180400, "cache_write_5m": 498700, "cache_write_1h": 0}}
}
```

## 7. What can be shared: `--json`

`tollproof trial show --json` prints one object. It is made to be shared, and `report.html` is built from it. It has a shorter list of the same fields, and the results.

- **Private names stay out.** Tasks that are not from Tollproof itself are called `task 1`, `task 2` and so on, in the order in which they first run. A model that is not in our price list is called `another model`. The names in the tool file are shown, because the result is about that tool.
- **Not in it:** the ID of the trial, times of day, hashes and install commands.

| Field | What it holds |
|---|---|
| `format`, `tollproof`, `system`, `mode`, `agent`, `agent_version`, `model`, `effort`, `cache_minutes`, `limit_dollars`, `limit_minutes`, `limit_turns`, `seed`, `tasks_from` | As in the plan |
| `label` | `measured`. With the fake agent it is `made up` |
| `date` | The day when the plan was made |
| `budget_dollars` | The last cap |
| `spent` | `{"at_least": 2.31, "at_most": 2.81}`: what all runs cost together, also warm-ups and repeats |
| `tasks` | The names of the tasks |
| `tools` | As in the plan, without `hash` |
| `pairs` | As in the plan |
| `runs` | One object for each run. `run`, `kind`, `pair` and `side` as in its start line, and the fields of its end line without `at`. `started` is the number of seconds since the first run started. A run without an end line is shown as `lost` |
| `results` | One object for each tool, in the order of the plan. See below |

**The result for one tool.** The numbers only use the runs that count, and only in pairs in which plain and this tool are both done. Only `repeats` and `provider` look at more. In a field with two sides, `plain` is the side without the tool and `tool` the side with it, and a side that has no such number is `null`. The rules are in `docs/METHOD.md`, in the section that the last column names.

A trial can stop before its first pair is done. Then all counts are 0 and all other numbers are `null`, but `repeats` and `provider` still show what they found. Reasons that look at runs do not apply without a run, so `the tool was not on`, `plain solved too few` and `a missing cost decides` are not in the list.

| Field | What it holds | Section |
|---|---|---|
| `tool` | Its name | |
| `verdict` | `NO VERDICT`, `NOT PROVEN`, `COSTS MORE`, `SAVES` or `SAVES, BUT SOLVED FEWER` | 9 |
| `reasons` | For `NO VERDICT`, every reason from the list below. Otherwise `[]` | 9 |
| `pairs`, `tasks` | How many pairs and tasks the numbers use | 9 |
| `missing_costs` | How many runs of both sides have no `cost` | 7 |
| `change`, `range` | The change in total cost and its likely range, as `[from, to]`. `null` if there is none. Missing costs count against the tool. If the plain side cost nothing that way, there is no change either | 9 |
| `change_at_best`, `range_at_best` | The same, but missing costs count in favour of the tool. Without missing costs these are the same numbers | 7 |
| `typical_change`, `tasks_cheaper`, `tasks_compared` | The change for the typical task, how many tasks got cheaper, and how many tasks have all their costs. The first is `null` if the last is 0 | 9 |
| `solved` | `{"plain": "9/10", "tool": "4/5"}`: the average share of solved runs, as a fraction in its lowest terms, such as `1` or `0` or `4/5` | 9 |
| `tasks_better`, `tasks_worse`, `luck` | How many tasks went better and worse with the tool, and the chance that luck gives a split like that. `null` if no task differs | 9 |
| `cost_per_solved_task` | `{"plain": 0.11, "tool": 0.12}`: all costs of a side divided by its solved runs. A side is `null` if it solved nothing, or if a cost is missing | 9 |
| `turns_per_run` | `{"plain": 9.0, "tool": 8.5}`: the average over the runs that have this number | 9 |
| `tokens_per_run` | `{"plain": {"input": 31.0, "output": 2810.5, ...}, "tool": {...}}`: the average of each of the five kinds of tokens, all models together, over the runs that have `tokens` | 9 |
| `runs_with_tool_on`, `runs_with_tool_used` | Out of `pairs` | 6 |
| `repeats` | `{"plain": 0, "tool": 1}`: how many runs of the whole trial were a second or third try for the same pair. Warm-ups are not in it | 7 |
| `first_prompt_from_cache` | `{"plain": 60.4, "tool": 61.2}`: the share of the first prompt that came from the cache, in percent. The average over the runs that have both numbers | 7 |
| `own_prices` | `{"plain": 0.0, "tool": 0.1}`: our price for the tokens of all runs that have `cost` and `tokens`, divided by their costs, minus 1, in percent. A side is `null` if one of those runs used a model without a known price, or Haiku 5.5 with a `largest_prompt` that is unknown or over 100,000 | 7 |
| `provider` | `{"plain": 0.4, "tool": 60.0}`: how much the provider's numbers differ from ours, in percent, over all runs of the trial. All of it is `null` if there is no `provider.json`, or if one of these two sides has a model without a known price or cost nothing by our numbers | 7 |
| `claim` | `{"percent": 60, "of": "cost", "answer": "NOT HERE", "change": -4.2, "range": [-18.9, 14.1]}`. The change and the range are those of `of`. For `output_tokens` both are `null` if a run that counts has no `tokens`. `answer` is `null` if there is no verdict. All of it is `null` if there is no claim to check | 10 |
| `pairs_for_10_percent` | How many pairs like these would confirm a saving of 10% in a trial with this tool alone, worked out from `change` and `range`. `null` if there is no `range` | 12 |

Every tool is judged by its own pairs. If a trial with several tools stops inside its last pair, a tool that ran there is finished, and the others are not.

The reasons, always in this order:

```text
not finished
too few tasks or pairs
the tool was not on
plain solved too few
a missing cost decides
the provider's numbers are missing
the provider's numbers do not match
the tool spends money elsewhere
```

## 8. What the fake agent does: `fake.toml`

The fake agent is for our own tests, and for trying out a trial without paying. It costs nothing, and all its numbers are made up. Without rules it solves every task, with costs that vary by chance and do not depend on the tool.

The user can give it a file with rules. Every run follows the first rule that fits it. No field is needed, and a rule without any of the first five is for every run.

```toml
[[rule]]
side = "some-token-saver"
pair = 3
solves = false
ends = "time_limit"
```

| Field | What it holds |
|---|---|
| `kind`, `side`, `pair`, `task`, `attempt` | Which runs the rule is for: `run` or `warm-up`, the name of the side, the number of the pair, the name of the task, and the first, second or third try |
| `solves` | `false` if the agent does not put in the solution |
| `writes`, `deletes` | Files by their path from the work folder: a table with the text of each one, and a list |
| `stays_behind` | `true` if it leaves a process that goes on and changes every work folder it can find |
| `looks_for` | Words to look for in everything that a curious agent could look at |
| `uses` | The names of the tools that it calls, one in each reply |
| `ends` | How the run ends, as in section 5, or `overspends`: it goes on after its limit until Tollproof stops it |
| `cost` | The cost of the run |
| `reports_cost` | `false` if the final result does not say what it cost |
| `tool_on`, `tool_used` | `yes`, `no` or `unknown` |
| `pause` | Seconds before each reply |

`bill`, a line before the first rule, names a file in which the agent itself notes every start and every cost. A path that is not absolute starts from the folder where the user started Tollproof. Our tests compare this file with the files of the trial.
