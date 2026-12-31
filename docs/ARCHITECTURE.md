# How the parts fit together

These diagrams follow `docs/PLAN.md`, so they show more than there is today. `tollproof scan` works, and `tollproof trial` works with the fake agent. Claude Code and the free start before a trial come in Phase 4, the container in Phase 5, tasks from your git history in Phase 6, and `report.html` in Phase 7.

## The whole tool

```mermaid
flowchart LR
    subgraph scan["tollproof scan: could it save me money?"]
        logs[("Claude Code logs<br/>read only")] --> reader["logs/<br/>reader and prices"]
        reader --> split["scan/<br/>split the spend"]
        split --> ceiling["scan/<br/>the most a tool could save"]
        split --> leaks["scan/<br/>leaks"]
        ceiling --> terminal["report/<br/>terminal, nothing saved"]
        leaks --> terminal
    end
    subgraph trial["tollproof trial: does it save me money?"]
        starter[("starter_tasks/")] --> tasks["trial/<br/>tasks with hidden tests"]
        repo[("Your git history")] --> tasks
        tasks --> plain["Plain agent"]
        tasks --> tested["Agent with one tool"]
        plain --> stats["trial/<br/>statistics"]
        tested --> stats
        stats --> report["report/<br/>verdict and report.html"]
    end
    ceiling -. "is a trial worth paying for?" .-> trial
    guard["tollproof guard, optional"] -. "is tested like any other tool" .-> tested
```

The agent is a plug. A fake agent and Claude Code fit the same place, so tests cost nothing.

## One trial

```mermaid
sequenceDiagram
    actor User
    participant T as Tollproof
    participant W as Work folder
    participant A as Agent
    participant G as Fresh copy for grading
    User->>T: trial run with a tool, 10 pairs, claim 60%
    T->>A: Free start of both sides, without a model call
    A-->>T: Nothing personal got in, and the tool loaded
    T->>User: At most 14% on your logs. 20 agent runs, warm-ups, limit per run. Continue?
    User->>T: Yes, with this budget cap
    Note over T: Tasks, pairs, order, versions and limits are now fixed and saved
    T->>A: One warm-up run per side, not in the result
    loop Each pair, both sides, random order
        T->>T: Write down the run and set aside its limit, if it fits under the cap
        T->>W: Copy in the task, without the real fix
        T->>A: Start, with or without the tool
        A->>W: Work on the task
        A-->>T: Cost, turns, tokens, and proof that the tool was on
        T->>G: Original task, the agent's changes, then the grader's own files
        G-->>T: Solved or not solved, and how many tests ran
        T->>T: Save the result, then free the rest of the money
    end
    opt Tested with an API key
        User->>T: Tokens of each side's key, from the provider's usage page
    end
    alt The trial can answer the question
        T-->>User: Verdict, claim check and report.html
    else A pair is missing, the tool was not on, or the numbers do not match
        T-->>User: NO VERDICT, the numbers and every reason
    end
```

A run that was started but has no result, because of a crash, is charged at its full limit and run again under a new ID.

## One run

```mermaid
flowchart LR
    runner["Tollproof<br/>trial/runner.py"] -- "command and input" --> keeper["Keeper, a small process<br/>trial/keeper.py"]
    keeper -- "starts" --> agent["The agent,<br/>or the tests of the task"]
    agent -- "starts" --> more["Other processes"]
    agent -- "one line for each step" --> runner
    runner -. "the run is over, or Tollproof is gone" .-> keeper
    keeper -. "ends all of them" .-> more
```

The keeper is there so that no agent goes on spending money while nobody watches. It notices when Tollproof is gone, also after a crash or a kill, and ends everything that the run started.

Every run gets four new folders outside the user's home folder: `work` with a copy of the task, and an empty `home`, `config` and `temp`. The grading gets a copy of its own. All of them are deleted after the run.

## Protected mode

For tools made by other people. The tool never sees the key. It has the internet only while it is installed, when there is no task file yet.

```mermaid
flowchart LR
    install["Empty container with internet<br/>install the tool"] -- "internet off,<br/>then add the task" --> box
    subgraph box["Container, no internet"]
        agent["Claude Code"] --- tool["Tool being tested"]
        work[("Throwaway copy<br/>of the task")]
        agent --> work
    end
    agent -- "requests without a key" --> relay["Relay<br/>removes any other key, adds ours,<br/>passes on model calls only"]
    relay --> provider["Model provider"]
    key[("One key per side,<br/>each in its own workspace<br/>with a low limit")] --> relay
    provider -. "usage page, read by the user" .-> check["Do the numbers match?"]
    work -- "changed files" --> grade["Another container<br/>hidden tests, no tool, no network"]
```

## The guard, if we build it

```mermaid
flowchart TD
    call["A tool call finishes"] --> works{"Did the hook work,<br/>and in time?"}
    works -- No --> silent["Say nothing"]
    works -- Yes --> stuck{"Same error 3 times,<br/>or a re-run with no file change?"}
    stuck -- No --> silent
    stuck -- Yes --> mode{"Which mode?"}
    mode -- off --> silent
    mode -- watch --> record["Only record it"]
    mode -- nudge --> before{"Already said so<br/>for this error?"}
    before -- Yes --> record
    before -- No --> note["Add one fixed sentence"]
```
