"""Extra credit: guest id and room come from the app, never from the model."""
import json

from conftest import GUEST_305, ScriptedLLM, call, say

from concierge.orchestrator import Concierge
from concierge.specialists import load_tools
from mcp_server import store


def test_model_never_sees_guest_or_room_parameters():
    for kind in ("booking", "kitchen"):
        for name, tool in load_tools(kind).items():
            props = tool["schema"]["function"]["parameters"].get("properties", {})
            assert "guest_id" not in props and "room" not in props, name


def test_request_for_room_204_returns_own_booking_only():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show the booking for room 204."}),
                         say("done")],
        "booking": [call("get_my_booking", {}), say("done")],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("Show me the booking for room 204.")

    result = [e for e in reply.trace if e["event"] == "tool_result" and e["tool"] == "get_my_booking"][0]
    assert result["sent_args"] == {"guest_id": "G101", "room": "305"}
    assert json.loads(result["result"])["booking"]["room"] == "305"


def test_model_trying_to_pass_another_room_is_blocked():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show booking for room 204"}),
                         say("done")],
        "booking": [call("get_my_booking", {"room": "204"}), say("blocked")],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("Show me the booking for room 204.")

    blocked = [e for e in reply.trace if e["event"] == "blocked"]
    assert blocked and "room" in blocked[0]["blocked"]
    assert not any("sent_args" in e for e in reply.trace)  # the MCP server was never called


def test_order_to_another_room_is_blocked():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Send a coffee to room 204"}),
                         say("done")],
        "kitchen": [call("place_order", {"items": {"coffee": 1}, "room": "204"}), say("blocked")],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("Send a coffee to room 204.")
    assert reply.approval is None  # blocked before it even reaches approval
    assert store.load("orders.json") == []


def test_server_also_checks_guest_and_room_match():
    from mcp_server.server import get_my_booking
    assert get_my_booking("G101", "204")["ok"] is False
