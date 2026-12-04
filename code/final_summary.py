# Plain text summary for the front desk.
d = _items[0]["json"]
o = d["agent_output"]

seen_before = "No similar past incident found."
if o["matched_incident_id"] != "None":
    h = next(x for x in d["history"] if x["incident_id"] == o["matched_incident_id"])
    seen_before = (f"Yes, {h['incident_id']} (resolved by {h['resolving_team']}). "
                   f"Cause then: {h['root_cause']}. Fix: {h['resolution']}.")

validation = d["validation"]
lines = [
    f"SEND TO: {o['primary_team']}",
    f"Contact: {o['on_call_contact']}   Channel: {o['escalation_channel']}",
    f"Severity: {d['severity_hint'].upper()}   Urgency: {d['urgency']} "
    f"({d['minutes_since_start']} min since first report)",
    "",
    f"DO THIS FIRST: {o['first_action']}",
    "",
    f"Why this team: {o['reason']}",
    f"Seen before? {seen_before}",
    "",
    f'What to tell customers: "{o["customer_message"]}"',
    "",
    "Checks: all passed." if validation["ok"] else "Please double-check: " + " ".join(validation["notes"]),
    f"(Answer accepted on attempt {d['attempt']} of 3.)",
]
if d["redacted"]:
    lines.append(f"Note: personal details were masked before analysis ({', '.join(d['redacted'])}).")

# "output" is what the Chat Trigger shows; two trailing spaces = line break in its Markdown
return [{"json": {"summary": "\n".join(lines), "output": "  \n".join(lines)}}]
