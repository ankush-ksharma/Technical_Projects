import json

from langchain_core.messages import AIMessage, ToolMessage
from langgraph.graph import MessagesState


class AgentState(MessagesState):
    usage: dict    # limit counters for the current request
    stopped: str   # set when a limit (or an error) stops the request


def pending_calls(messages):
    """Tool calls from the last model reply that don't have a result yet."""
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], AIMessage):
            done = {m.tool_call_id for m in messages[i + 1:] if isinstance(m, ToolMessage)}
            return [c for c in messages[i].tool_calls if c["id"] not in done]
    return []


def error(message):
    return json.dumps({"ok": False, "error": message})
