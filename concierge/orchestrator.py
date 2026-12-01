"""Orchestrator graph and the Concierge session that the app talks to.

    START -> orchestrator (model) -> specialists (runs one specialist graph per step) -> orchestrator ... -> END

The orchestrator's only tools are the two specialists. Its message history is
kept by the LangGraph checkpointer, one thread per guest session.
"""
import uuid
from dataclasses import dataclass, field

import yaml
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from concierge import prompts
from concierge.limits import LimitReached, use_model, use_tool
from concierge.llm import chat
from concierge.specialists import build_specialist
from concierge.state import AgentState, error, pending_calls
from mcp_server.store import ROOT, now

SPECIALIST_TOOLS = {
    "ask_booking_specialist": (
        "booking",
        "Ask the booking specialist about the guest's room, stay dates and status, or to check in / check out. "
        "It cannot see the chat, so give a complete instruction.",
    ),
    "ask_kitchen_specialist": (
        "kitchen",
        "Ask the kitchen specialist about the menu, stock, allergens, kitchen hours, or to place a room-service "
        "order. It cannot see the chat, so give a complete instruction.",
    ),
}


def load_config(name):
    with open(ROOT / "config" / name) as f:
        return yaml.safe_load(f)


def specialist_schema(name, description):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {
                    "instruction": {
                        "type": "string",
                        "description": "A complete, self-contained request for the specialist.",
                    }
                },
                "required": ["instruction"],
            },
        },
    }


def build_orchestrator(llm, ctx, approval_tools, limits):
    specialists = {
        tool: build_specialist(kind, llm, ctx, approval_tools, limits)
        for tool, (kind, _) in SPECIALIST_TOOLS.items()
    }
    schemas = [specialist_schema(tool, desc) for tool, (_, desc) in SPECIALIST_TOOLS.items()]

    def orchestrator(state):
        try:
            usage = use_model(state["usage"], limits, "orchestrator")
        except LimitReached as e:
            return {"messages": [AIMessage(str(e))], "stopped": str(e)}
        system = SystemMessage(prompts.ORCHESTRATOR.format(now=now().strftime("%A %Y-%m-%d %H:%M")))
        try:
            reply = llm("orchestrator", [system] + state["messages"], schemas)
        except Exception as e:
            msg = f"Sorry, I could not reach the AI service: {e}"
            return {"messages": [AIMessage(msg)], "stopped": msg}
        return {"messages": [reply], "usage": usage}

    def stop(pending, message):
        # answer every open tool call so the saved history stays valid for the next turn
        closed = [ToolMessage(error("Stopped."), tool_call_id=c["id"], name=c["name"]) for c in pending]
        return {"messages": closed + [AIMessage(message)], "stopped": message}

    def call_specialist(state):
        # Runs again from the top when resuming after an approval, so no side
        # effects before the specialist graph is invoked.
        pending = pending_calls(state["messages"])
        call = pending[0]
        if call["name"] not in specialists:
            msg = ToolMessage(error(f"Tool '{call['name']}' is not allowed for the orchestrator."),
                              tool_call_id=call["id"], name=call["name"],
                              artifact={"blocked": "orchestrator only has the two specialist tools"})
            return {"messages": [msg]}
        try:
            usage = use_tool(state["usage"], limits, call["name"])
        except LimitReached as e:
            return stop(pending, str(e))

        # the specialist starts with only the instruction, it never sees the chat
        instruction = call["args"].get("instruction", "")
        out = specialists[call["name"]].invoke(
            {"messages": [HumanMessage(instruction)], "usage": usage, "stopped": ""}
        )
        if out.get("stopped"):
            return stop(pending, out["stopped"])
        answer = ToolMessage(out["messages"][-1].content, tool_call_id=call["id"], name=call["name"])
        return {"messages": [answer], "usage": out["usage"]}

    def after_orchestrator(state):
        return "specialists" if pending_calls(state["messages"]) and not state.get("stopped") else END

    def after_specialists(state):
        if state.get("stopped"):
            return END
        return "specialists" if pending_calls(state["messages"]) else "orchestrator"

    graph = StateGraph(AgentState)
    graph.add_node("orchestrator", orchestrator)
    graph.add_node("specialists", call_specialist)
    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges("orchestrator", after_orchestrator, ["specialists", END])
    graph.add_conditional_edges("specialists", after_specialists, ["specialists", "orchestrator", END])
    return graph.compile(checkpointer=InMemorySaver())


@dataclass
class Reply:
    text: str = ""
    approval: dict | None = None   # {"agent", "tool", "args"} while waiting for the guest
    trace: list = field(default_factory=list)


class Concierge:
    """One guest session. ctx comes from the app login, never from the chat."""

    def __init__(self, ctx, llm=chat, limits_file="limits.yaml", approval_tools=None):
        self.ctx = dict(ctx)
        if approval_tools is None:
            approval_tools = load_config("approval.yaml")["require_approval"]
        self.graph = build_orchestrator(llm, self.ctx, set(approval_tools), load_config(limits_file))
        self.config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        self.pending = None
        self.trace = []
        self.user_text = ""

    @property
    def history(self):
        return self.graph.get_state(self.config).values.get("messages", [])

    def ask(self, text):
        if self.pending:
            raise RuntimeError("Waiting for the guest to approve or reject first.")
        self.user_text = text
        self.trace = []
        # usage and stopped are reset for every new guest message
        return self._run({"messages": [HumanMessage(text)], "usage": {}, "stopped": ""})

    def decide(self, approved):
        self.pending = None
        self.trace.append({"agent": "guest", "event": "approval_decision", "approved": approved})
        return self._run(Command(resume=approved))

    def _run(self, graph_input):
        for namespace, update in self.graph.stream(graph_input, self.config,
                                                   stream_mode="updates", subgraphs=True):
            for node, value in update.items():
                if node == "__interrupt__" and namespace:
                    continue  # reported again at the top level
                self.trace += trace_events(node, value)

        state = self.graph.get_state(self.config)
        if state.interrupts:
            self.pending = state.interrupts[0].value
            return Reply(approval=self.pending, trace=self.trace)
        return Reply(text=state.values["messages"][-1].content, trace=self.trace)


def trace_events(node, value):
    """Turn one LangGraph node update into readable trace events."""
    if node == "__interrupt__":
        return [{"agent": i.value["agent"], "event": "approval_requested",
                 "tool": i.value["tool"], "args": i.value["args"]} for i in value]

    agent = "orchestrator" if node == "specialists" else node.removesuffix("_tools")
    events = []
    for m in (value or {}).get("messages", []):
        if isinstance(m, AIMessage) and m.tool_calls:
            for c in m.tool_calls:
                if c["name"] in SPECIALIST_TOOLS:
                    events.append({"agent": agent, "event": "delegate", "to": c["name"],
                                   "instruction": c["args"].get("instruction")})
                else:
                    events.append({"agent": agent, "event": "tool_call", "tool": c["name"], "args": c["args"]})
        elif isinstance(m, AIMessage):
            events.append({"agent": agent, "event": "answer", "text": m.content})
        elif isinstance(m, ToolMessage):
            e = {"agent": agent, "event": "tool_result", "tool": m.name, "result": m.content}
            if m.artifact:
                e.update(m.artifact)
                if "blocked" in m.artifact:
                    e["event"] = "blocked"
            events.append(e)
    if (value or {}).get("stopped"):
        events.append({"agent": agent, "event": "limit", "message": value["stopped"]})
    return events


def describe(approval, ctx):
    """Human readable text for the approve/reject box."""
    args = approval["args"]
    room = ctx["room"]
    if approval["tool"] == "place_order":
        items = ", ".join(f"{qty} x {item}" for item, qty in args.get("items", {}).items())
        when = args.get("deliver_at") or "as soon as possible"
        return f"Place a room-service order for room {room}: {items}. Delivery: {when}."
    if approval["tool"] == "request_checkout":
        return f"Check out of room {room} at {args.get('time') or 'now'}."
    if approval["tool"] == "request_checkin":
        return f"Check in to room {room} now."
    return f"{approval['tool']} {args}"
