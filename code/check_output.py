# Guardrail: check the agent's answer against the sheet data.
# The item comes from "Pair Answer": the agent input fields plus the agent's "output".
import re

data = dict(_items[0]["json"])
out = data.pop("output", None)
data.pop("error", None)  # set when the agent failed (On Error: Continue)
problems = []

if not isinstance(out, dict):
    problems.append("Your answer was not in the required JSON format.")
else:
    team = next((t for t in data["teams"] if t["team"] == out.get("primary_team")), None)
    if team is None:
        problems.append(f'primary_team "{out.get("primary_team")}" is not an exact team name from the '
                        f'team directory. Use one of: {", ".join(data["team_names"])}.')
    elif (out.get("on_call_contact") != team["on_call_contact"]
          or out.get("escalation_channel") != team["escalation_channel"]):
        problems.append(f"Contact details must be copied from the team directory: "
                        f"{team['on_call_contact']} and {team['escalation_channel']}.")

    incident_id = str(out.get("matched_incident_id") or "").strip()
    if incident_id != "None" and incident_id not in data["incident_ids"]:
        problems.append(f'matched_incident_id "{incident_id}" is not in the incident history. '
                        f'Use a real ID or "None".')

    just_monitor = re.compile(r"\b(just|only|simply)\s+(monitor|wait|watch)|keep an eye|wait and see"
                              r"|no action|^\s*monitor", re.IGNORECASE)
    if data["severity_hint"] == "high" and just_monitor.search(out.get("first_action") or ""):
        problems.append("Severity is high, so the first action cannot be to just monitor. "
                        "Escalate to the on-call team now.")

return [{"json": {**data, "agent_output": out, "passed": not problems, "problems": problems}}]
