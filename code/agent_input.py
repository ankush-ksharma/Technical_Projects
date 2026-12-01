# Builds the agent's input.
# First attempt: the items are the incident plus every row of both sheet tabs (from "Gather Context").
# Retry: the single item is the failed check result, which already carries everything.
first = _items[0]["json"]

if "problems" in first:
    data = {k: v for k, v in first.items() if k not in ("problems", "passed", "agent_output")}
    data["attempt"] = first["attempt"] + 1
    data["feedback"] = " ".join(first["problems"])
    return [{"json": data}]

incident = next(i["json"] for i in _items if "error_summary" in i["json"])
teams = [i["json"] for i in _items if "team" in i["json"]]
history = [i["json"] for i in _items if "incident_id" in i["json"]]

return [{"json": {
    **incident,
    "attempt": 1,
    "feedback": "",
    "teams": teams,
    "team_names": [t["team"] for t in teams],
    "history": history,
    "incident_ids": [h["incident_id"] for h in history],
}}]
