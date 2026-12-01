from conftest import GUEST_305, ScriptedLLM, call, say

from concierge.orchestrator import Concierge
from concierge.specialists import BOOKING_TOOLS, KITCHEN_TOOLS, load_tools
from mcp_server import store


def blocked(trace):
    return [e for e in trace if e["event"] == "blocked"]


def test_allow_lists_do_not_overlap():
    assert not BOOKING_TOOLS & KITCHEN_TOOLS


def test_kitchen_gets_only_kitchen_tools():
    tools = set(load_tools("kitchen"))
    assert tools == KITCHEN_TOOLS
    assert not tools & BOOKING_TOOLS


def test_booking_gets_only_booking_tools():
    tools = set(load_tools("booking"))
    assert tools == BOOKING_TOOLS
    assert not tools & KITCHEN_TOOLS


def test_models_only_see_their_own_tools():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "hi"}),
                         call("ask_booking_specialist", {"instruction": "hi"}), say("done")],
        "kitchen": [say("ok")],
        "booking": [say("ok")],
    })
    Concierge(GUEST_305, llm=llm).ask("hi")
    assert set(llm.seen_tools["kitchen"]) == KITCHEN_TOOLS
    assert set(llm.seen_tools["booking"]) == BOOKING_TOOLS
    assert set(llm.seen_tools["orchestrator"]) == {"ask_booking_specialist", "ask_kitchen_specialist"}


def test_kitchen_cannot_call_booking_tool_even_if_model_tries():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Check the guest out."}), say("done")],
        "kitchen": [call("request_checkout", {}), say("could not do it")],
    })
    bot = Concierge(GUEST_305, llm=llm)
    reply = bot.ask("check me out")

    assert reply.approval is None  # blocked before approval is even considered
    assert blocked(reply.trace)[0]["tool"] == "request_checkout"
    assert "not allowed" in llm.seen_messages["kitchen"][-1].content
    g = [g for g in store.load("guests.json") if g["id"] == "G101"][0]
    assert g["status"] == "checked-in" and "scheduled_checkout" not in g


def test_booking_cannot_call_kitchen_tool_even_if_model_tries():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Order a coffee."}), say("done")],
        "booking": [call("place_order", {"items": {"coffee": 1}}), say("could not")],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("coffee")
    assert blocked(reply.trace)[0]["tool"] == "place_order"
    assert store.load("orders.json") == []


def test_orchestrator_cannot_call_business_tools_directly():
    llm = ScriptedLLM({"orchestrator": [call("get_my_booking", {}), say("done")]})
    reply = Concierge(GUEST_305, llm=llm).ask("booking?")
    assert blocked(reply.trace)[0]["agent"] == "orchestrator"
