"""Booking and Kitchen specialists, each a small LangGraph graph:

    START -> <kind> (model) -> <kind>_tools (one tool call per step) -> back to <kind> ... -> END

The safety rules are in the tools node, in code:
  - allow-list: only tools listed for this specialist are loaded or run
  - context: guest_id / room are injected from the session, the model can't set them
  - approval: tools in approval.yaml call interrupt(), which pauses the whole conversation
  - limits: model calls and tool runs are counted in the state
"""
import copy

from langchain_core.messages import SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from concierge import mcp_client, prompts
from concierge.limits import LimitReached, use_model, use_tool
from concierge.state import AgentState, error, pending_calls
from mcp_server.store import now

# Allow-lists. A specialist only ever receives the tools named here.
BOOKING_TOOLS = {"get_my_booking", "request_checkin", "request_checkout"}
KITCHEN_TOOLS = {"get_menu", "kitchen_status", "place_order"}

SPECIALISTS = {
    "booking": {"tools": BOOKING_TOOLS, "prompt": prompts.BOOKING},
    "kitchen": {"tools": KITCHEN_TOOLS, "prompt": prompts.KITCHEN},
}

CONTEXT_KEYS = ("guest_id", "room")


def to_openai_tool(mcp_tool):
    """Turn an MCP tool into an OpenAI tool schema, hiding guest_id/room from the model."""
    params = copy.deepcopy(mcp_tool["input_schema"])
    props = params.get("properties", {})
    context_params = [k for k in CONTEXT_KEYS if k in props]
    for k in context_params:
        del props[k]
    params["required"] = [r for r in params.get("required", []) if r not in context_params]

    schema = {
        "type": "function",
        "function": {
            "name": mcp_tool["name"],
            "description": mcp_tool["description"] or "",
            "parameters": params,
        },
    }
    return {"schema": schema, "context_params": context_params}


def load_tools(kind):
    allowed = SPECIALISTS[kind]["tools"]
    return {t["name"]: to_openai_tool(t) for t in mcp_client.list_tools() if t["name"] in allowed}


def build_specialist(kind, llm, ctx, approval_tools, limits):
    tools = load_tools(kind)
    schemas = [t["schema"] for t in tools.values()]
    prompt = SPECIALISTS[kind]["prompt"]

    def agent(state):
        try:
            usage = use_model(state["usage"], limits, kind)
        except LimitReached as e:
            return {"stopped": str(e)}
        system = SystemMessage(prompt.format(now=now().strftime("%A %Y-%m-%d %H:%M")))
        try:
            reply = llm(kind, [system] + state["messages"], schemas)
        except Exception as e:
            return {"stopped": f"Sorry, the {kind} specialist could not reach the AI service: {e}"}
        return {"messages": [reply], "usage": usage}

    def run_tool(state):
        # Note: if interrupt() pauses here, this function runs again from the top
        # on resume, so nothing with side effects may happen before interrupt().
        call = pending_calls(state["messages"])[0]
        name, args = call["name"], call["args"]

        def result(content, usage=state["usage"], **artifact):
            msg = ToolMessage(content, tool_call_id=call["id"], name=name, artifact=artifact or None)
            return {"messages": [msg], "usage": usage}

        if name not in tools:
            return result(error(f"Tool '{name}' is not allowed for the {kind} specialist."),
                          blocked="not in this specialist's allow-list")

        overridden = [k for k in CONTEXT_KEYS if k in args]
        if overridden:
            return result(error("Guest and room come from the logged-in session and cannot be changed. "
                                "Only the logged-in guest's own booking and room can be used."),
                          blocked=f"model tried to set {overridden} to {args}")

        try:
            usage = use_tool(state["usage"], limits, name)
        except LimitReached as e:
            return {"stopped": str(e)}

        if name in approval_tools:
            approved = interrupt({"agent": kind, "tool": name, "args": args})
            if not approved:
                return result(error("The guest rejected this action. Nothing was changed."), usage,
                              approved=False)

        sent = dict(args)
        for key in tools[name]["context_params"]:
            sent[key] = ctx[key]
        content = mcp_client.call_tool(name, sent)
        if name in approval_tools:
            # the model never saw the approval step, so tell it what happened
            content = f"The guest approved this action and it was executed. Result: {content}"
        return result(content, usage, sent_args=sent)

    def after_agent(state):
        if state.get("stopped"):
            return END
        return f"{kind}_tools" if pending_calls(state["messages"]) else END

    def after_tools(state):
        if state.get("stopped"):
            return END
        return f"{kind}_tools" if pending_calls(state["messages"]) else kind

    graph = StateGraph(AgentState)
    graph.add_node(kind, agent)
    graph.add_node(f"{kind}_tools", run_tool)
    graph.add_edge(START, kind)
    graph.add_conditional_edges(kind, after_agent, [f"{kind}_tools", END])
    graph.add_conditional_edges(f"{kind}_tools", after_tools, [f"{kind}_tools", kind, END])
    # no checkpointer here: it inherits the orchestrator's, which is what lets
    # an interrupt in here pause the whole conversation and resume later
    return graph.compile()
