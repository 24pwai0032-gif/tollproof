# How the parts fit together

These diagrams follow `docs/PLAN.md`. So far only the `tollgate` command itself exists.

## The whole tool

```mermaid
flowchart LR
    subgraph scan["tollgate scan: could it save me money?"]
        logs[("Claude Code logs<br/>read only")] --> reader["logs/<br/>reader and prices"]
        reader --> split["scan/<br/>split the spend"]
        split --> ceiling["scan/<br/>the most a tool could save"]
        split --> leaks["scan/<br/>leaks"]
        ceiling --> terminal["report/<br/>terminal, nothing saved"]
        leaks --> terminal
    end
    subgraph trial["tollgate trial: does it save me money?"]
        starter[("starter_tasks/")] --> tasks["trial/<br/>tasks with hidden tests"]
        repo[("Your git history")] --> tasks
        tasks --> plain["Plain agent"]
        tasks --> tested["Agent with one tool"]
        plain --> stats["trial/<br/>statistics"]
        tested --> stats
        stats --> report["report/<br/>verdict and report.html"]
    end
    ceiling -. "is a trial worth paying for?" .-> trial
    guard["tollgate guard, optional"] -. "is tested like any other tool" .-> tested
```

The agent is a plug. A fake agent and Claude Code fit the same place, so tests cost nothing.

## One trial

```mermaid
sequenceDiagram
    actor User
    participant T as Tollgate
    participant W as Work folder
    participant A as Agent
    participant G as Fresh copy for grading
    User->>T: trial run with a tool, 10 pairs, claim 60%
    T->>A: Free start of both sides, without a model call
    A-->>T: Nothing personal got in, and the tool loaded
    T->>User: At most 14% on your logs. 20 agent runs and 2 tiny warm-ups. Continue?
    User->>T: Yes, with this budget cap
    Note over T: Pairs, order and versions are now fixed
    T->>A: One warm-up run per side, not counted
    loop Each pair, both sides, random order
        T->>W: Copy in the task, without the real fix
        T->>A: Start, with or without the tool
        A->>W: Work on the task
        A-->>T: Cost, turns, tokens, and proof that the tool was on
        T->>G: Original task, the agent's changes and the hidden tests
        G-->>T: Solved or not solved
        T->>T: Save this run
    end
    alt Every pair finished
        T-->>User: Verdict, claim check and report.html
    else Stopped early
        T-->>User: Progress only, no verdict
    end
```

## Where the key is

Only for tools made by other people. The tool being tested never sees the key, and never has the internet.

```mermaid
flowchart LR
    subgraph box["Container, no internet"]
        agent["Claude Code"] --- tool["Tool being tested"]
        work[("Throwaway copy<br/>of the task")]
        agent --> work
    end
    agent -- "requests without a key" --> relay["Relay<br/>adds the key"]
    relay --> provider["Model provider"]
    key[("Separate key with<br/>a low limit")] --> relay
    work -- "changed files" --> grade["Another container<br/>hidden tests, no tool"]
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
