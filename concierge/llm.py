import os

from langchain_openai import ChatOpenAI

_model = None


def chat(agent_name, messages, tools):
    """One model call, returns an AIMessage.

    agent_name is unused here, but the test fake uses it to pick a script.
    """
    global _model
    if _model is None:
        kwargs = {"model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"), "use_responses_api": False}
        # reasoning models (gpt-5.x) only allow tools on chat completions with effort "none"
        if os.getenv("OPENAI_REASONING_EFFORT"):
            kwargs["reasoning_effort"] = os.getenv("OPENAI_REASONING_EFFORT")
        _model = ChatOpenAI(**kwargs)

    model = _model.bind_tools(tools) if tools else _model
    return model.invoke(messages)
