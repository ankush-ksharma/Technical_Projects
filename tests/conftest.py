import itertools

import pytest
from langchain_core.messages import AIMessage

from concierge import agents

GUEST_305 = {"guest_id": "G101", "room": "305"}

ids = itertools.count(1)


@pytest.fixture(autouse=True)
def fresh_data(tmp_path, monkeypatch):
    """Every test gets its own copy of the mock data and a fixed clock (breakfast time)."""
    monkeypatch.setenv("HOSTEL_RUN_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("HOSTEL_NOW", "2026-11-28T08:30")


def call(name, args):
    """A model reply that calls a tool."""
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": "x"}])


def say(text):
    """A model reply with a plain answer."""
    return AIMessage(text)


@pytest.fixture
def fake_model(monkeypatch):
    """Replaces OpenAI. Use: seen = fake_model({"orchestrator": [...], "kitchen": [...]}).

    Each agent plays its own list of replies. The last reply repeats forever,
    which is how the loop tests work. `seen` records what each agent was given.
    """
    def install(scripts):
        seen = {"scripts": {k: list(v) for k, v in scripts.items()}, "tools": {}, "messages": {}}

        def call_model(agent, messages, tools):
            seen["tools"][agent] = {t["function"]["name"] for t in tools}
            seen["messages"][agent] = list(messages)
            script = seen["scripts"][agent]
            reply = script.pop(0) if len(script) > 1 else script[0]
            # new ids every time, like a real model (LangGraph merges messages with the same id)
            new_calls = [{**c, "id": f"call_{next(ids)}"} for c in reply.tool_calls]
            return reply.model_copy(update={"id": None, "tool_calls": new_calls})

        monkeypatch.setattr(agents, "call_model", call_model)
        return seen

    return install
