"""The most each kind of token saver could save. docs/METHOD.md section 4 has the rules.

A ceiling only holds if the agent takes the same steps. Always say that next to it.
"""

# Each kind of tool, and the parts of the spend that it touches.
TOUCHES = {
    "command_output": ("command_output",),
    "all_tool_output": ("command_output", "file_reads", "other_tools"),
    "replies": ("replies",),
    "thinking": ("thinking",),
}


def ceilings(spend: dict[str, float]) -> dict[str, float]:
    """What those parts cost in full, as if a tool removed all of them for free."""
    return {kind: sum(spend[part] for part in parts) for kind, parts in TOUCHES.items()}
