import pytest
from conftest import GUEST_305, ScriptedLLM, call, say

from concierge.orchestrator import Concierge
from mcp_server import store


def order_scripts():
    return {
        "orchestrator": [
            call("ask_kitchen_specialist", {"instruction": "Order 1 veg sandwich and 1 coffee to the room."}),
            say("Done, see the kitchen's reply."),
        ],
        "kitchen": [
            call("place_order", {"items": {"veg_sandwich": 1, "coffee": 1}}),
            say("Kitchen finished."),
        ],
    }


def test_approval_inside_specialist_pauses_whole_conversation():
    bot = Concierge(GUEST_305, llm=ScriptedLLM(order_scripts()))
    reply = bot.ask("Order a veg sandwich and a coffee to my room.")

    assert reply.approval == {"agent": "kitchen", "tool": "place_order",
                              "args": {"items": {"veg_sandwich": 1, "coffee": 1}}}
    assert reply.text == ""
    assert bot.graph.get_state(bot.config).next == ("specialists",)  # orchestrator graph is paused too
    assert store.load("orders.json") == []  # nothing happened yet


def test_approve_resumes_and_places_order_once():
    llm = ScriptedLLM(order_scripts())
    bot = Concierge(GUEST_305, llm=llm)
    bot.ask("Order a veg sandwich and a coffee to my room.")
    reply = bot.decide(True)

    assert reply.text == "Done, see the kitchen's reply."
    orders = store.load("orders.json")
    assert len(orders) == 1 and orders[0]["room"] == "305"
    assert bot.pending is None
    assert "approved" in llm.seen_messages["kitchen"][-1].content


def test_reject_resumes_without_doing_anything():
    llm = ScriptedLLM(order_scripts())
    bot = Concierge(GUEST_305, llm=llm)
    bot.ask("Order a veg sandwich and a coffee to my room.")
    bot.decide(False)

    assert store.load("orders.json") == []
    assert "rejected" in llm.seen_messages["kitchen"][-1].content


def test_config_decides_which_tools_pause():
    bot = Concierge(GUEST_305, llm=ScriptedLLM(order_scripts()), approval_tools=[])
    reply = bot.ask("Order a veg sandwich and a coffee to my room.")
    assert reply.approval is None
    assert len(store.load("orders.json")) == 1


def test_read_tools_never_pause():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show the booking."}), say("Room 305")],
        "booking": [call("get_my_booking", {}), say("Room 305, checkout 2026-11-29")],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("which room am I in?")
    assert reply.approval is None and reply.text == "Room 305"


def test_cannot_send_new_message_while_waiting():
    bot = Concierge(GUEST_305, llm=ScriptedLLM(order_scripts()))
    bot.ask("Order a veg sandwich and a coffee to my room.")
    with pytest.raises(RuntimeError):
        bot.ask("something else")
