# Turn one chat message into the same 4 fields the Manual Trigger path sets in Incident Input.
# Expected format, one item per line (labels are not case-sensitive):
#   What happened: ...
#   Error message: ...            (optional)
#   Customers affected: ...
#   Minutes since first report: ...
# Lines without a known label are treated as part of "What happened".
import re

text = str(_items[0]["json"].get("chatInput") or "")

# the whole label must match, so a sentence like "Customers say checkout fails: ..." stays in the summary
LABELS = [
    ("error_summary", r"what happened|what is happening|error summary|summary|report|problem|issue|incident"),
    ("specific_error", r"(specific |exact )?error( message)?|message customers see"),
    ("users_affected", r"(customers|users|people)( affected)?|affected|how many( affected)?"),
    ("minutes_since_start", r"minutes( since (the )?(first report|start|started))?|since first report|how long"),
]

fields = {"error_summary": [], "specific_error": [], "users_affected": [], "minutes_since_start": []}
for line in text.splitlines():
    line = line.strip().lstrip("-*• ").strip()
    if not line:
        continue
    key = None
    match = re.match(r"([A-Za-z][A-Za-z ']{1,40}?)\s*(\([^)]*\))?\s*:\s*(.*)", line)
    if match:
        label = match.group(1).strip()
        key = next((k for k, pattern in LABELS if re.fullmatch(pattern, label, re.I)), None)
    if key:
        fields[key].append(match.group(3).strip())
    else:
        fields["error_summary"].append(line)

values = {k: " ".join(v).strip() for k, v in fields.items()}
if values["specific_error"].lower() in ("none", "n/a", "na", "-", "no", "unknown"):
    values["specific_error"] = ""

minutes = None
number = re.search(r"\d+(?:\.\d+)?", values["minutes_since_start"])
if number:
    minutes = float(number.group())
    if re.search(r"\b(h|hr|hrs|hour|hours)\b", values["minutes_since_start"], re.I):
        minutes *= 60
    minutes = int(minutes) if minutes == int(minutes) else minutes

missing = []
if not values["error_summary"]:
    missing.append("What happened")
if not values["users_affected"]:
    missing.append("Customers affected")
if minutes is None:
    missing.append("Minutes since first report")

return [{"json": {
    "error_summary": values["error_summary"],
    "specific_error": values["specific_error"],
    "users_affected": values["users_affected"],
    "minutes_since_start": minutes,
    "complete": not missing,
    "missing": missing,
}}]
