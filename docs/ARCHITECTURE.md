# How the parts fit together

These diagrams follow `docs/PLAN.md`. So far only the `tollgate` command itself exists.

## The whole tool

```mermaid
flowchart LR
    subgraph scan["tollgate scan"]
        logs[("Claude Code logs<br/>read only")] --> reader["logs/<br/>reader and prices"]
        reader --> db[("SQLite<br/>counts and hashes only")]
        db --> detect["detect/<br/>re-runs, error streaks,<br/>repeat reads"]
        detect --> terminal["report/<br/>terminal summary"]
    end
    subgraph trial["tollgate trial"]
        repo[("Your git history")] --> tasks["trial/<br/>tasks with hidden tests"]
        starter[("starter_tasks/")] --> tasks
        tasks --> plain["Plain Claude Code"]
        tasks --> tested["Claude Code<br/>with the tool being tested"]
        plain --> stats["trial/<br/>statistics"]
        tested --> stats
        stats --> report["report/<br/>verdict and report.html"]
    end
    guard["tollgate guard"] -. "is tested like any other tool" .-> tested
```

## One trial

```mermaid
sequenceDiagram
    actor User
    participant T as Tollgate
    participant W as Clean folder
    participant A as Claude Code
    User->>T: trial run with a plugin and 10 pairs
    T->>User: This is 20 agent runs. Budget cap? Continue?
    User->>T: Yes
    Note over T: Pairs, order and version are now fixed
    loop Each pair, both sides, random order
        T->>W: Copy in the task, without the real fix
        T->>A: Start, with or without the plugin
        A->>W: Work on the task
        A-->>T: Cost, turns and tokens
        T->>W: Copy in the hidden tests and run them
        W-->>T: Solved or not solved
        T->>T: Save this run
    end
    alt Every pair finished
        T-->>User: Verdict and report.html
    else Stopped early
        T-->>User: Progress only, no verdict
    end
```

## The guard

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
