"""Names that may be shown. Tools and models can have private names, so only known ones are."""

from tollproof.logs.prices import MODELS

# The tools that come with Claude Code: docs/log-format.md section 3.
SHOWN_TOOLS = frozenset(
    "Agent Artifact AskUserQuestion Bash CodeHost CronCreate CronDelete CronList Edit "
    "EndConversation EnterPlanMode EnterWorktree ExitPlanMode ExitWorktree Glob Grep "
    "ListAgents ListConnectors ListMcpResourcesTool ListPlugins ListSkills LSP McpEvents "
    "Monitor NotebookEdit PowerShell propose_skills PushNotification Read "
    "ReadMcpResourceTool ReadNotifications RemoteTrigger REPL ReportFindings ScheduleWakeup "
    "SearchMcpRegistry SearchPlugins SearchSkills SendFeedback SendMessage SendUserFile "
    "ShareOnboardingGuide Skill SubagentHandback SuggestConnectors SuggestPluginInstall "
    "SuggestSkills TaskCreate TaskGet TaskList TaskOutput TaskStop TaskUpdate TodoWrite "
    "ToolSearch WaitForMcpServers WebFetch WebSearch Workflow Write".split()
)
MCP_TOOL, ANOTHER_TOOL, ANOTHER_MODEL = "MCP tool", "another tool", "another model"


def tool_name(name: str) -> str:
    if name.startswith("mcp__"):
        return MCP_TOOL
    return name if name in SHOWN_TOOLS else ANOTHER_TOOL


def model_name(name: str) -> str:
    """A company can give a model a private name that looks like one from Anthropic."""
    return name if name in MODELS else ANOTHER_MODEL
