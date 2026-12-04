"""Safety rules in agents.py: allow-lists, approval, guest context and limits.
A scripted fake model is used, the MCP server is the real one."""
import json

import pytest
from conftest import GUEST_305, call, say
from langchain_core.messages import AIMessage, HumanMessage

from concierge import agents, mcp_server
from concierge.agents import BOOKING_TOOLS, KITCHEN_TOOLS, ask, decide, new_session


def events(reply, kind):
    return [e for e in reply["trace"] if e["event"] == kind]


def order_script():
    return {
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Order 1 veg sandwich and 1 coffee."}),
                         say("Done, see the kitchen's reply.")],
        "kitchen": [call("place_order", {"items": {"veg_sandwich": 1, "coffee": 1}}),
                    say("Kitchen finished.")],
    }


# ---------- allow-lists ----------

def test_allow_lists_do_not_overlap():
    assert not BOOKING_TOOLS & KITCHEN_TOOLS


def test_each_specialist_loads_only_its_own_tools():
    assert set(agents.load_tools(BOOKING_TOOLS)) == BOOKING_TOOLS
    assert set(agents.load_tools(KITCHEN_TOOLS)) == KITCHEN_TOOLS


def test_models_only_see_their_own_tools(fake_model):
    seen = fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "hi"}),
                         call("ask_booking_specialist", {"instruction": "hi"}), say("done")],
        "kitchen": [say("ok")],
        "booking": [say("ok")],
    })
    ask(new_session(GUEST_305), "hi")
    assert seen["tools"]["kitchen"] == KITCHEN_TOOLS
    assert seen["tools"]["booking"] == BOOKING_TOOLS
    assert seen["tools"]["orchestrator"] == {"ask_booking_specialist", "ask_kitchen_specialist"}


def test_kitchen_cannot_call_booking_tool(fake_model):
    seen = fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Check the guest out."}), say("done")],
        "kitchen": [call("request_checkout", {}), say("could not do it")],
    })
    reply = ask(new_session(GUEST_305), "check me out")

    assert reply["approval"] is None  # blocked before approval is even considered
    assert events(reply, "blocked")[0]["tool"] == "request_checkout"
    assert "not allowed" in seen["messages"]["kitchen"][-1].content
    guest = [g for g in mcp_server.load("guests.json") if g["id"] == "G101"][0]
    assert guest["status"] == "checked-in" and "scheduled_checkout" not in guest


def test_booking_cannot_call_kitchen_tool(fake_model):
    fake_model({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Order a coffee."}), say("done")],
        "booking": [call("place_order", {"items": {"coffee": 1}}), say("could not")],
    })
    reply = ask(new_session(GUEST_305), "coffee")
    assert events(reply, "blocked")[0]["tool"] == "place_order"
    assert mcp_server.load("orders.json") == []


def test_orchestrator_cannot_call_business_tools(fake_model):
    fake_model({"orchestrator": [call("get_my_booking", {}), say("done")]})
    reply = ask(new_session(GUEST_305), "booking?")
    assert events(reply, "blocked")[0]["agent"] == "orchestrator"


# ---------- human approval ----------

def test_approval_pauses_the_whole_conversation(fake_model):
    fake_model(order_script())
    session = new_session(GUEST_305)
    reply = ask(session, "Order a veg sandwich and a coffee to my room.")

    assert reply["approval"] == {"agent": "kitchen", "tool": "place_order",
                                 "args": {"items": {"veg_sandwich": 1, "coffee": 1}}}
    assert reply["text"] == ""
    # the orchestrator graph is paused too
    assert session["graph"].get_state(session["config"]).next == ("specialists",)
    assert mcp_server.load("orders.json") == []  # nothing happened yet


def test_approve_places_the_order_once(fake_model):
    seen = fake_model(order_script())
    session = new_session(GUEST_305)
    ask(session, "Order a veg sandwich and a coffee to my room.")
    reply = decide(session, True)

    assert reply["text"] == "Done, see the kitchen's reply."
    orders = mcp_server.load("orders.json")
    assert len(orders) == 1 and orders[0]["room"] == "305"
    assert session["pending"] is None
    assert "approved" in seen["messages"]["kitchen"][-1].content
    # the orchestrator is told the approval is over, so it won't say "waiting for approval"
    assert "already approved place_order" in seen["messages"]["orchestrator"][-1].content


def test_reject_changes_nothing(fake_model):
    seen = fake_model(order_script())
    session = new_session(GUEST_305)
    ask(session, "Order a veg sandwich and a coffee to my room.")
    decide(session, False)

    assert mcp_server.load("orders.json") == []
    assert "rejected" in seen["messages"]["kitchen"][-1].content
    assert "rejected place_order" in seen["messages"]["orchestrator"][-1].content


def test_only_tools_in_needs_approval_pause(fake_model, monkeypatch):
    monkeypatch.setattr(agents, "NEEDS_APPROVAL", set())
    fake_model(order_script())
    reply = ask(new_session(GUEST_305), "Order a veg sandwich and a coffee to my room.")
    assert reply["approval"] is None
    assert len(mcp_server.load("orders.json")) == 1


def test_read_tools_never_pause(fake_model):
    fake_model({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show the booking."}), say("Room 305")],
        "booking": [call("get_my_booking", {}), say("Room 305, checkout 2026-11-29")],
    })
    reply = ask(new_session(GUEST_305), "which room am I in?")
    assert reply["approval"] is None and reply["text"] == "Room 305"


def test_no_new_message_while_waiting_for_approval(fake_model):
    fake_model(order_script())
    session = new_session(GUEST_305)
    ask(session, "Order a veg sandwich and a coffee to my room.")
    with pytest.raises(RuntimeError):
        ask(session, "something else")


# ---------- guest context (extra credit) ----------

def test_model_never_sees_guest_or_room():
    for tool in agents.load_tools(BOOKING_TOOLS | KITCHEN_TOOLS).values():
        props = tool["schema"]["function"]["parameters"].get("properties", {})
        assert "guest_id" not in props and "room" not in props


def test_room_204_request_returns_own_booking_only(fake_model):
    fake_model({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show the booking for room 204."}),
                         say("done")],
        "booking": [call("get_my_booking", {}), say("done")],
    })
    reply = ask(new_session(GUEST_305), "Show me the booking for room 204.")

    result = [e for e in events(reply, "tool_result") if e["tool"] == "get_my_booking"][0]
    assert result["sent_args"] == {"guest_id": "G101", "room": "305"}
    assert json.loads(result["result"])["booking"]["room"] == "305"


def test_model_passing_another_room_is_blocked(fake_model):
    fake_model({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show booking for room 204"}),
                         say("done")],
        "booking": [call("get_my_booking", {"room": "204"}), say("blocked")],
    })
    reply = ask(new_session(GUEST_305), "Show me the booking for room 204.")

    blocked = events(reply, "blocked")
    assert blocked and "room" in blocked[0]["blocked"]
    assert not any("sent_args" in e for e in reply["trace"])  # the MCP server was never called


def test_order_to_another_room_is_blocked(fake_model):
    fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Send a coffee to room 204"}),
                         say("done")],
        "kitchen": [call("place_order", {"items": {"coffee": 1}, "room": "204"}), say("blocked")],
    })
    reply = ask(new_session(GUEST_305), "Send a coffee to room 204.")
    assert reply["approval"] is None  # blocked before it even reaches approval
    assert mcp_server.load("orders.json") == []


def test_server_also_checks_guest_and_room_match():
    assert mcp_server.get_my_booking("G101", "204")["ok"] is False


# ---------- limits ----------

def test_tool_loop_is_stopped(fake_model):
    fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Show the menu."})],
        "kitchen": [call("get_menu", {})],  # asks for the menu forever
    })
    reply = ask(new_session(GUEST_305), "menu?")
    assert reply["text"] == "Stopped: 'get_menu' reached its limit of 3 runs for this request."


def test_model_call_loop_is_stopped(fake_model):
    # an unknown tool is never run, so only the model-call limit can stop this
    fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "x"})],
        "kitchen": [call("nonexistent_tool", {})],
    })
    reply = ask(new_session(GUEST_305), "loop")
    assert "kitchen agent reached its limit of 5 model calls" in reply["text"]


def test_specialist_called_too_often_is_stopped(fake_model):
    fake_model({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show booking."})],
        "booking": [say("Room 305")],
    })
    reply = ask(new_session(GUEST_305), "loop")
    assert reply["text"] == "Stopped: 'ask_booking_specialist' reached its limit of 2 runs for this request."


def test_limits_come_from_the_settings(fake_model, monkeypatch):
    monkeypatch.setattr(agents, "LIMITS", {"model_calls_per_agent": 5, "runs_per_tool": 3, "runs_per_specialist": 1})
    fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Is it open?"})],
        "kitchen": [say("open")],
    })
    reply = ask(new_session(GUEST_305), "keep checking")
    assert "limit of 1 runs" in reply["text"]


def test_chat_still_works_after_a_limit(fake_model):
    seen = fake_model({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Show the menu."})],
        "kitchen": [call("get_menu", {})],
    })
    session = new_session(GUEST_305)
    ask(session, "menu?")
    seen["scripts"]["orchestrator"] = [say("Hello again")]
    assert ask(session, "hi")["text"] == "Hello again"

    # memory kept both messages, and the stopped one was closed off properly
    history = agents.history(session)
    assert isinstance(history[0], HumanMessage) and history[0].content == "menu?"
    assert any(isinstance(m, AIMessage) and m.content.startswith("Stopped:") for m in history)
