import itertools

import pytest
from langchain_core.messages import AIMessage


@pytest.fixture(autouse=True)
def fresh_data(tmp_path, monkeypatch):
    """Every test gets its own copy of the mock data and a fixed clock (breakfast time)."""
    monkeypatch.setenv("HOSTEL_RUN_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("HOSTEL_NOW", "2026-11-28T08:30")
    return tmp_path / "runtime"


GUEST_305 = {"guest_id": "G101", "room": "305"}


_ids = itertools.count(1)


def call(name, args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": f"call_{next(_ids)}"}])


def say(text):
    return AIMessage(text)


class ScriptedLLM:
    """Fake model: each agent replays its own list of replies. No network."""

    def __init__(self, scripts):
        self.scripts = {k: list(v) for k, v in scripts.items()}
        self.seen_tools = {}
        self.seen_messages = {}

    def __call__(self, agent, messages, tools):
        self.seen_tools[agent] = [t["function"]["name"] for t in tools]
        self.seen_messages[agent] = list(messages)
        script = self.scripts[agent]
        # a script with one reply left keeps repeating it (used for the loop tests)
        reply = script.pop(0) if len(script) > 1 else script[0]
        # return a fresh message with new ids every time, like a real model does
        # (LangGraph replaces messages that share an id instead of appending them)
        new_calls = [{**c, "id": f"call_{next(_ids)}"} for c in reply.tool_calls]
        return reply.model_copy(update={"id": None, "tool_calls": new_calls})
