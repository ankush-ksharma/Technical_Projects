# Decision validation with simple rules:
#  1. does the first action fit the severity?
#  2. does the customer message tone fit the urgency?
import re

d = _items[0]["json"]
out = d["agent_output"]
action = (out.get("first_action") or "").lower()
notes = []

contacts_team = bool(re.search(r"contact|call|page|escalat|notify|alert|message|post|raise|report", action))
mentions_channel = out["escalation_channel"].lower() in action or out["on_call_contact"].lower() in action

if d["severity_hint"] == "high" and not (contacts_team and mentions_channel):
    notes.append("High severity: the first action should contact the on-call team through its channel "
                 "or email right away.")
if d["severity_hint"] == "medium" and not contacts_team:
    notes.append("Medium severity: the first action should at least raise it with the owning team.")

# ignore negated phrases like "do not page on-call" before looking for paging
positive = re.sub(r"\b(do not|don't|no need to|without)\s+\w+", "", action)
pages = re.search(r"\b(page|paging)\s+(the\s+)?(on-?call|team)|\bwake\b|\bimmediately\b|\burgent\b", positive)
if d["severity_hint"] == "low" and pages:
    notes.append("Low severity: paging the on-call team immediately may be more than needed.")

tone_for_urgency = {
    "new": ["calm", "apologetic"],
    "ongoing": ["apologetic", "urgent"],
    "prolonged": ["urgent"],
}
ok_tones = tone_for_urgency[d["urgency"]]
if out.get("tone") not in ok_tones:
    notes.append(f'The customer message tone is "{out.get("tone")}" but a {d["urgency"]} incident needs '
                 f'{" or ".join(ok_tones)}.')

return [{"json": {**d, "validation": {"ok": not notes, "notes": notes}}}]
