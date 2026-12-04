d = _items[0]["json"]

summary = "\n".join([
    "NEEDS MANUAL ROUTING",
    "",
    f"The routing agent could not give a valid answer after {d['attempt']} attempts (1 try + 2 retries).",
    "Please ask the support team lead to pick the team by hand.",
    "",
    f"Reported: {d['error_summary']}",
    f"Severity: {d['severity_hint']}, urgency: {d['urgency']}",
    f"Problems with the last answer: {' '.join(d['problems'])}",
])

# "output" is what the Chat Trigger shows; two trailing spaces = line break in its Markdown
return [{"json": {"summary": summary, "output": summary.replace("\n", "  \n")}}]
