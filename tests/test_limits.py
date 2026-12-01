from conftest import GUEST_305, ScriptedLLM, call, say
from langchain_core.messages import AIMessage, HumanMessage

from concierge.orchestrator import Concierge


def test_specialist_tool_loop_is_stopped():
    # kitchen keeps asking for the menu forever
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Show the menu."})],
        "kitchen": [call("get_menu", {})],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("menu?")
    assert reply.text == "Stopped: 'get_menu' reached its limit of 3 runs for this request."


def test_model_call_limit_is_stopped():
    # the model keeps calling an unknown tool; the tool cap doesn't apply, the model-call cap does
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "x"})],
        "kitchen": [call("nonexistent_tool", {})],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("loop")
    assert "kitchen agent reached its limit of 5 model calls" in reply.text


def test_orchestrator_calling_specialist_too_often_is_stopped():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_booking_specialist", {"instruction": "Show booking."})],
        "booking": [say("Room 305")],
    })
    reply = Concierge(GUEST_305, llm=llm).ask("loop")
    assert reply.text == "Stopped: 'ask_booking_specialist' reached its limit of 2 runs for this request."


def test_tight_demo_limits():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Is it open?"})],
        "kitchen": [say("open")],
    })
    reply = Concierge(GUEST_305, llm=llm, limits_file="limits_demo.yaml").ask("keep checking")
    assert "limit of 1 runs" in reply.text


def test_conversation_still_works_after_a_limit():
    llm = ScriptedLLM({
        "orchestrator": [call("ask_kitchen_specialist", {"instruction": "Show the menu."})],
        "kitchen": [call("get_menu", {})],
    })
    bot = Concierge(GUEST_305, llm=llm)
    bot.ask("menu?")
    llm.scripts["orchestrator"] = [say("Hello again")]
    assert bot.ask("hi").text == "Hello again"
    # memory kept both turns, and the stopped turn was closed off properly
    history = bot.history
    assert isinstance(history[0], HumanMessage) and history[0].content == "menu?"
    assert any(isinstance(m, AIMessage) and m.content.startswith("Stopped:") for m in history)
