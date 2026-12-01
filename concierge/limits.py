"""Per-request limits. Usage is a plain dict kept in the graph state, e.g.
{"model:kitchen": 2, "tool:get_menu": 1}. It is reset for every guest message.
"""


class LimitReached(Exception):
    pass


def use_model(usage, limits, agent):
    key = f"model:{agent}"
    usage = {**usage, key: usage.get(key, 0) + 1}
    cap = limits["max_model_calls"][agent]
    if usage[key] > cap:
        raise LimitReached(f"Stopped: the {agent} agent reached its limit of {cap} model calls for this request.")
    return usage


def use_tool(usage, limits, tool):
    key = f"tool:{tool}"
    usage = {**usage, key: usage.get(key, 0) + 1}
    caps = limits["max_tool_runs"]
    cap = caps.get(tool, caps["default"])
    if usage[key] > cap:
        raise LimitReached(f"Stopped: '{tool}' reached its limit of {cap} runs for this request.")
    return usage
