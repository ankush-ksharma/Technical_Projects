"""The concierge: an orchestrator agent and two specialist agents (booking and kitchen).

Orchestrator graph:  START -> orchestrator -> specialists -> orchestrator ... -> END
Specialist graph:    START -> booking -> booking_tools -> booking ... -> END   (same for kitchen)

The orchestrator only has two tools: ask_booking_specialist and ask_kitchen_specialist.
Calling one runs that specialist's graph. The specialists get their tools from the MCP
server (concierge/mcp_server.py).

The safety rules are checked in run_tool(), in code, not in the prompts:
  - allow-list: a specialist only gets, and can only run, its own tools
  - guest context: guest_id and room come from the login, the model can't set them
  - approval: tools in NEEDS_APPROVAL pause the whole conversation until the guest decides
  - limits: model calls and tool runs are counted for every guest message
"""
import asyncio
import copy
import json
import os
import sys
import uuid

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, MessagesState, StateGraph
from langgraph.types import Command, interrupt
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from concierge.mcp_server import ROOT, now

# ---------- settings ----------

BOOKING_TOOLS = {"get_my_booking", "request_checkin", "request_checkout"}
KITCHEN_TOOLS = {"get_menu", "kitchen_status", "place_order"}

# data/config.json decides which tools need the guest's approval, and the limits per guest message
CONFIG = json.loads((ROOT / "data" / "config.json").read_text())
NEEDS_APPROVAL = set(CONFIG["needs_approval"])
LIMITS = CONFIG["limits_per_request"]

# filled in from the login, never by the model
GUEST_KEYS = ("guest_id", "room")

SPECIALISTS = {
    "ask_booking_specialist": "booking",
    "ask_kitchen_specialist": "kitchen",
}

# ---------- prompts ----------

ORCHESTRATOR_PROMPT = """You are the concierge at Sunrise Hostel. You chat with one guest who is already logged in.
Current time: {now}.

You have no access to hostel systems yourself. You have two specialists that you call like tools:
- ask_booking_specialist: the guest's room, stay dates, booking status, check-in and checkout.
- ask_kitchen_specialist: menu, prices, allergens, stock, kitchen hours and room-service orders.

How to work:
- The specialists do not see this chat. Every instruction must make sense on its own: include all details
  the guest gave and write dates and times as YYYY-MM-DD HH:MM (work out "tomorrow" from the current time).
- The system already knows the guest and their room. Never ask the guest for an id or room number.
- If a request covers both areas, ask both specialists and give the guest one combined answer.
  When the guest mentions their stay (e.g. "I check out at 7 tomorrow"), confirm it with the booking specialist.
- Pass booking and order requests on even if they mention another room or guest. Access rules are enforced
  by the system, not by you, and the specialists only ever see the logged-in guest's data.
- If a detail needed for an action is missing (what to order, check-in or checkout, what time), ask the guest
  a short question instead of guessing. You can still look things up that help them decide.
- Check-in, checkout and orders are approved by the guest in an approval box the system shows while the
  specialist is working. By the time you get the specialist's answer the approval is already over, so if it
  says the action was done, tell the guest it is done (never "ready for approval" or "waiting for approval").
  Don't ask "are you sure?" yourself and don't mention approval in the instruction, just pass the request on.
- Only say something was done if the specialist confirms it. If the guest rejected an action or a specialist
  refused, say so plainly.
- Politely decline anything that is not about the guest's stay or the hostel kitchen.
- Keep replies short and friendly.
"""

BOOKING_PROMPT = """You are the booking specialist at Sunrise Hostel. You act for one logged-in guest.
The system fills in who the guest is, so never ask for an id or room number.
Current time: {now}.

Tools:
- get_my_booking: read the guest's booking. No approval needed.
- request_checkin / request_checkout: change the booking. The system asks the guest to approve these.

Rules:
- Read the booking before any check-in or checkout.
- If the action does not fit the booking (already checked out, not arrived yet, time after the stay ends),
  don't call the tool, explain why.
- If it is not clear whether the guest wants check-in or checkout, say so instead of guessing.
- Only report an action as done if the tool result has "ok": true. If the guest rejected it or the tool
  returned an error, say so plainly.
"""

KITCHEN_PROMPT = """You are the kitchen specialist at Sunrise Hostel. You act for one logged-in guest.
Orders always go to the guest's own room, which the system fills in.
Current time: {now}.

Tools:
- get_menu, kitchen_status: read only, no approval needed.
- place_order: places a room-service order. The system asks the guest to approve it.

Rules:
- Before ordering, check the menu (for item ids and stock) and check the kitchen is open at the delivery time.
- Use menu item ids in place_order. If something asked for is not on the menu, say so and don't order it.
- If the kitchen is closed at that time or an item is out of stock, don't place the order. Explain and suggest
  an alternative (opening hours, other items).
- If you were not told what to order, don't order anything, just say what is available.
- The only service is room-service delivery to the guest's room. Don't offer anything else (takeaway etc.).
- When listing food mention allergens, and always point out items that contain peanuts.
- Only report an order as placed if the tool result has "ok": true, and give the order id and total.
  If the guest rejected it or the tool returned an error, say so plainly.
"""

# ---------- the model ----------

model = None


def call_model(agent, messages, tools):
    """One call to OpenAI. The tests replace this function with a scripted fake."""
    global model
    if model is None:
        settings = {"model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"), "use_responses_api": False}
        if os.getenv("OPENAI_REASONING_EFFORT"):  # needed for gpt-5.x models
            settings["reasoning_effort"] = os.getenv("OPENAI_REASONING_EFFORT")
        model = ChatOpenAI(**settings)
    return model.bind_tools(tools).invoke(messages)


# ---------- MCP client ----------
# Every call starts the server, does one request and stops it. Slow-ish but simple.

def mcp_server_params():
    # pass our environment on so HOSTEL_NOW and HOSTEL_RUN_DIR reach the server
    return StdioServerParameters(command=sys.executable, args=[str(ROOT / "concierge" / "mcp_server.py")],
                                 cwd=str(ROOT), env=dict(os.environ))


async def mcp_request(tool=None, args=None):
    async with stdio_client(mcp_server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            if tool is None:
                return (await session.list_tools()).tools
            result = await session.call_tool(tool, args)
            text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
            return error(text) if result.isError else text


def mcp_list_tools():
    return asyncio.run(mcp_request())


def mcp_call_tool(name, args):
    try:
        return asyncio.run(mcp_request(name, args))
    except Exception as e:
        return error(f"Tool server error: {e}")


def load_tools(allowed):
    """OpenAI tool schemas for the allowed MCP tools, with guest_id and room taken out."""
    tools = {}
    for t in mcp_list_tools():
        if t.name not in allowed:
            continue
        params = copy.deepcopy(t.inputSchema)
        props = params.get("properties", {})
        takes_guest = "guest_id" in props
        for key in GUEST_KEYS:
            props.pop(key, None)
        params["required"] = [r for r in params.get("required", []) if r not in GUEST_KEYS]
        schema = {"type": "function",
                  "function": {"name": t.name, "description": t.description or "", "parameters": params}}
        tools[t.name] = {"schema": schema, "takes_guest": takes_guest}
    return tools


# ---------- helpers ----------

class State(MessagesState):
    usage: dict    # limit counters for the current guest message
    stopped: str   # set when a limit or an error stops the request


def error(message):
    return json.dumps({"ok": False, "error": message})


def open_calls(messages):
    """Tool calls from the last model reply that have no result yet."""
    for i in range(len(messages) - 1, -1, -1):
        if isinstance(messages[i], AIMessage):
            done = {m.tool_call_id for m in messages[i + 1:] if isinstance(m, ToolMessage)}
            return [c for c in messages[i].tool_calls if c["id"] not in done]
    return []


def add_use(usage, key):
    return {**usage, key: usage.get(key, 0) + 1}


def system_prompt(prompt):
    return SystemMessage(prompt.format(now=now().strftime("%A %Y-%m-%d %H:%M")))


# ---------- specialist graph ----------

def build_specialist(kind, guest):
    allowed = BOOKING_TOOLS if kind == "booking" else KITCHEN_TOOLS
    prompt = BOOKING_PROMPT if kind == "booking" else KITCHEN_PROMPT
    tools = load_tools(allowed)
    schemas = [t["schema"] for t in tools.values()]

    def think(state):
        usage = add_use(state["usage"], f"model:{kind}")
        if usage[f"model:{kind}"] > LIMITS["model_calls_per_agent"]:
            return {"stopped": f"Stopped: the {kind} agent reached its limit of "
                               f"{LIMITS['model_calls_per_agent']} model calls for this request."}
        try:
            reply = call_model(kind, [system_prompt(prompt)] + state["messages"], schemas)
        except Exception as e:
            return {"stopped": f"Sorry, the {kind} specialist could not reach the AI service: {e}"}
        return {"messages": [reply], "usage": usage}

    def run_tool(state):
        # If interrupt() pauses this node, LangGraph runs it again from the top when the
        # guest decides. So nothing may change any data before interrupt() is reached.
        call = open_calls(state["messages"])[0]
        name, args = call["name"], call["args"]
        usage = state["usage"]

        def reply(content, **extra):
            msg = ToolMessage(content, tool_call_id=call["id"], name=name, artifact=extra or None)
            return {"messages": [msg], "usage": usage}

        # 1. allow-list
        if name not in tools:
            return reply(error(f"Tool '{name}' is not allowed for the {kind} specialist."),
                         blocked="not in this specialist's allow-list")

        # 2. the model may not choose the guest or the room
        tried = [k for k in GUEST_KEYS if k in args]
        if tried:
            return reply(error("Guest and room come from the logged-in session and cannot be changed. "
                               "Only the logged-in guest's own booking and room can be used."),
                         blocked=f"model tried to set {tried} to {args}")

        # 3. limit per tool
        usage = add_use(usage, f"tool:{name}")
        if usage[f"tool:{name}"] > LIMITS["runs_per_tool"]:
            return {"stopped": f"Stopped: '{name}' reached its limit of {LIMITS['runs_per_tool']} runs for this request."}

        # 4. human approval
        if name in NEEDS_APPROVAL:
            approved = interrupt({"agent": kind, "tool": name, "args": args})
            if not approved:
                return reply(error("The guest rejected this action. Nothing was changed."), approved=False)

        # 5. add guest_id and room from the login and call the MCP server
        sent = dict(args)
        if tools[name]["takes_guest"]:
            sent.update(guest)
        content = mcp_call_tool(name, sent)
        if name in NEEDS_APPROVAL:
            # the model never saw the approval box, so tell it what happened
            content = f"The guest approved this action and it was executed. Result: {content}"
            return reply(content, sent_args=sent, approved=True)
        return reply(content, sent_args=sent)

    def after_think(state):
        if state.get("stopped") or not open_calls(state["messages"]):
            return END
        return f"{kind}_tools"

    def after_tool(state):
        if state.get("stopped"):
            return END
        return f"{kind}_tools" if open_calls(state["messages"]) else kind

    graph = StateGraph(State)
    graph.add_node(kind, think)
    graph.add_node(f"{kind}_tools", run_tool)
    graph.add_edge(START, kind)
    graph.add_conditional_edges(kind, after_think, [f"{kind}_tools", END])
    graph.add_conditional_edges(f"{kind}_tools", after_tool, [f"{kind}_tools", kind, END])
    # No checkpointer here. It uses the orchestrator's, which is why an interrupt()
    # in a specialist pauses the whole conversation.
    return graph.compile()


# ---------- orchestrator graph ----------

def specialist_tool(name, about):
    return {"type": "function", "function": {
        "name": name,
        "description": about + " It cannot see the chat, so give a complete instruction.",
        "parameters": {"type": "object", "required": ["instruction"], "properties": {
            "instruction": {"type": "string", "description": "A complete, self-contained request."}}},
    }}


ORCHESTRATOR_TOOLS = [
    specialist_tool("ask_booking_specialist", "Ask the booking specialist about the guest's room, stay dates "
                                              "and status, or to check in / check out."),
    specialist_tool("ask_kitchen_specialist", "Ask the kitchen specialist about the menu, stock, allergens, "
                                              "kitchen hours, or to place a room-service order."),
]


def build_orchestrator(guest):
    specialists = {tool: build_specialist(kind, guest) for tool, kind in SPECIALISTS.items()}

    def think(state):
        usage = add_use(state["usage"], "model:orchestrator")
        if usage["model:orchestrator"] > LIMITS["model_calls_per_agent"]:
            msg = f"Stopped: the orchestrator agent reached its limit of {LIMITS['model_calls_per_agent']} model calls for this request."
            return {"messages": [AIMessage(msg)], "stopped": msg}
        try:
            reply = call_model("orchestrator", [system_prompt(ORCHESTRATOR_PROMPT)] + state["messages"],
                               ORCHESTRATOR_TOOLS)
        except Exception as e:
            msg = f"Sorry, I could not reach the AI service: {e}"
            return {"messages": [AIMessage(msg)], "stopped": msg}
        return {"messages": [reply], "usage": usage}

    def stop(calls, message):
        # answer every open call so the saved chat history stays valid for the next message
        closed = [ToolMessage(error("Stopped."), tool_call_id=c["id"], name=c["name"]) for c in calls]
        return {"messages": closed + [AIMessage(message)], "stopped": message}

    def run_specialist(state):
        # Runs again from the top after an approval, so nothing may change data before invoke().
        calls = open_calls(state["messages"])
        call = calls[0]
        if call["name"] not in specialists:
            msg = ToolMessage(error(f"Tool '{call['name']}' is not allowed for the orchestrator."),
                              tool_call_id=call["id"], name=call["name"],
                              artifact={"blocked": "orchestrator only has the two specialist tools"})
            return {"messages": [msg]}

        usage = add_use(state["usage"], f"tool:{call['name']}")
        if usage[f"tool:{call['name']}"] > LIMITS["runs_per_specialist"]:
            return stop(calls, f"Stopped: '{call['name']}' reached its limit of "
                               f"{LIMITS['runs_per_specialist']} runs for this request.")

        # the specialist only gets the instruction, never the chat
        instruction = call["args"].get("instruction", "")
        out = specialists[call["name"]].invoke({"messages": [HumanMessage(instruction)], "usage": usage, "stopped": ""})
        if out.get("stopped"):
            return stop(calls, out["stopped"])
        text = out["messages"][-1].content

        # The orchestrator never sees the approval box either. Tell it the approval is already
        # over, or it may tell the guest the action is still "waiting for approval".
        for m in out["messages"]:
            if isinstance(m, ToolMessage) and m.artifact and "approved" in m.artifact:
                if m.artifact["approved"]:
                    note = f"The guest already approved {m.name} and it has been carried out."
                else:
                    note = f"The guest rejected {m.name}, so it was not carried out."
                text = f"{note}\nSpecialist's report: {text}"

        answer = ToolMessage(text, tool_call_id=call["id"], name=call["name"])
        return {"messages": [answer], "usage": out["usage"]}

    def after_think(state):
        if state.get("stopped") or not open_calls(state["messages"]):
            return END
        return "specialists"

    def after_specialist(state):
        if state.get("stopped"):
            return END
        return "specialists" if open_calls(state["messages"]) else "orchestrator"

    graph = StateGraph(State)
    graph.add_node("orchestrator", think)
    graph.add_node("specialists", run_specialist)
    graph.add_edge(START, "orchestrator")
    graph.add_conditional_edges("orchestrator", after_think, ["specialists", END])
    graph.add_conditional_edges("specialists", after_specialist, ["specialists", "orchestrator", END])
    # the checkpointer keeps the chat history (one thread per session) and the paused state
    return graph.compile(checkpointer=InMemorySaver())


# ---------- a guest session (used by app.py and run_reference.py) ----------
# A session is a plain dict. ask() and decide() return a dict:
#   {"text": final answer, "approval": None or {"agent", "tool", "args"}, "trace": [events]}

def new_session(guest):
    """guest = {"guest_id": ..., "room": ...} from the login, never from the chat."""
    return {
        "guest": dict(guest),
        "graph": build_orchestrator(dict(guest)),
        "config": {"configurable": {"thread_id": str(uuid.uuid4())}},
        "pending": None,   # the approval we are waiting for
        "trace": [],
        "question": "",
    }


def ask(session, text):
    if session["pending"]:
        raise RuntimeError("Waiting for the guest to approve or reject first.")
    session["question"] = text
    session["trace"] = []
    # usage and stopped start fresh for every guest message
    return run(session, {"messages": [HumanMessage(text)], "usage": {}, "stopped": ""})


def decide(session, approved):
    session["pending"] = None
    session["trace"].append({"agent": "guest", "event": "approval_decision", "approved": approved})
    return run(session, Command(resume=approved))


def run(session, graph_input):
    graph, config = session["graph"], session["config"]
    for namespace, update in graph.stream(graph_input, config, stream_mode="updates", subgraphs=True):
        for node, value in update.items():
            if node == "__interrupt__" and namespace:
                continue  # the same interrupt is reported again at the top level
            session["trace"] += trace_events(node, value)

    state = graph.get_state(config)
    if state.interrupts:
        session["pending"] = state.interrupts[0].value
        return {"text": "", "approval": session["pending"], "trace": session["trace"]}
    return {"text": state.values["messages"][-1].content, "approval": None, "trace": session["trace"]}


def history(session):
    return session["graph"].get_state(session["config"]).values.get("messages", [])


def trace_events(node, value):
    """Turn one LangGraph update into simple trace events for the UI and the saved traces."""
    if node == "__interrupt__":
        return [{"agent": i.value["agent"], "event": "approval_requested",
                 "tool": i.value["tool"], "args": i.value["args"]} for i in value]

    value = value or {}
    agent = "orchestrator" if node == "specialists" else node.removesuffix("_tools")
    events = []
    for m in value.get("messages", []):
        if isinstance(m, AIMessage) and m.tool_calls:
            for c in m.tool_calls:
                if c["name"] in SPECIALISTS:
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
    if value.get("stopped"):
        events.append({"agent": agent, "event": "limit", "message": value["stopped"]})
    return events


def describe_approval(approval, guest):
    """Text for the Approve / Reject box."""
    args, room = approval["args"], guest["room"]
    if approval["tool"] == "place_order":
        items = ", ".join(f"{qty} x {item}" for item, qty in args.get("items", {}).items())
        return f"Place a room-service order for room {room}: {items}. Delivery: {args.get('deliver_at') or 'as soon as possible'}."
    if approval["tool"] == "request_checkout":
        return f"Check out of room {room} at {args.get('time') or 'now'}."
    if approval["tool"] == "request_checkin":
        return f"Check in to room {room} now."
    return f"{approval['tool']} {args}"
