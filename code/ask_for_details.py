# Chat reply when the message is missing a required field. Nothing is sent to the agent.
d = _items[0]["json"]

lines = [
    f"I need a little more before I can route this. Missing: {', '.join(d['missing'])}.",
    "",
    "Please send the whole report again in this format (Shift+Enter starts a new line):",
    "",
    "What happened: (what customers or colleagues reported)",
    "Error message: (exact text customers see, or none)",
    "Customers affected: (for example: about 300, a handful, everyone)",
    "Minutes since first report: (for example: 25)",
]

# two trailing spaces = line break in the chat window's Markdown
return [{"json": {"output": "  \n".join(lines)}}]
