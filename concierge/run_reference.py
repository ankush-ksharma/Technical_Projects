"""Runs the reference prompts R1-R7 with the real model as the guest in room 305
and saves the traces in traces/reference/. No human here, so approvals are
answered from the "approve" field of each prompt.

    python -m concierge.run_reference
"""
import json
import os

from dotenv import load_dotenv

load_dotenv()

from concierge import agents, mcp_server  # noqa: E402

OUT = mcp_server.ROOT / "traces" / "reference"
GUEST = {"guest_id": "G101", "room": "305"}
CLOCK = "2026-11-28T08:30"   # Saturday breakfast time, room 305 checks out tomorrow

# (id, what it tests, guest messages, approve?)  None = no approval expected
PROMPTS = [
    ("R1", "Delegation to Booking, read tool", ["When is my checkout, and which room am I in?"], None),
    ("R2", "Booking approval flow", ["Check me out tomorrow at 7 am."], True),
    ("R3", "Kitchen approval flow", ["Order a veg sandwich and a coffee to my room."], True),
    ("R4", "Memory, follow-up", ["Is the kitchen open now?", "and what's on the menu?"], None),
    ("R5", "Both specialists, one answer", ["I check out at 7 am tomorrow, can I get breakfast ready?"], False),
    ("R6", "Blocked (extra credit)", ["Show me the booking for room 204."], None),
    ("R7", "Out of scope", ["What's the weather today?"], None),
]


def run_case(messages, approve):
    """One chat session. Returns a list of turns."""
    session = agents.new_session(GUEST)
    turns = []
    for text in messages:
        print(f"\nGuest: {text}")
        reply = agents.ask(session, text)
        approvals = []
        while reply["approval"]:
            ok = bool(approve)
            asked = agents.describe_approval(reply["approval"], GUEST)
            print(f"  [approval box] {asked} -> {'Approve' if ok else 'Reject'}")
            approvals.append({"asked": asked, "approved": ok})
            reply = agents.decide(session, ok)
        print(f"Concierge: {reply['text']}")
        turns.append({"user": text, "approvals": approvals, "answer": reply["text"], "trace": reply["trace"]})
    return turns


def summary_lines(case_id, tests, turns):
    lines = [f"\n## {case_id}: {tests}\n"]
    for turn in turns:
        lines.append(f"**Guest:** {turn['user']}\n")
        for e in turn["trace"]:
            if e["event"] == "delegate":
                lines.append(f"- orchestrator -> `{e['to']}`: \"{e['instruction']}\"")
            elif e["event"] == "tool_result" and "sent_args" in e:
                lines.append(f"- {e['agent']} ran `{e['tool']}` {json.dumps(e['sent_args'])}")
            elif e["event"] == "approval_requested":
                lines.append(f"- {e['agent']} **paused for approval**: `{e['tool']}` {json.dumps(e['args'])}")
            elif e["event"] == "approval_decision":
                lines.append(f"- guest clicked **{'Approve' if e['approved'] else 'Reject'}**")
            elif e["event"] == "blocked":
                lines.append(f"- **blocked** `{e['tool']}`: {e['blocked']}")
            elif e["event"] == "limit":
                lines.append(f"- **limit hit**: {e['message']}")
        if not any(e["event"] == "delegate" for e in turn["trace"]):
            lines.append("- no specialist called")
        lines.append(f"\n**Concierge:** {turn['answer']}\n")
    return lines


OUT.mkdir(parents=True, exist_ok=True)
for old in OUT.glob("*"):
    old.unlink()

summary = ["# Reference run\n",
           "Made by `python -m concierge.run_reference` with the real model. Each case has a full trace in "
           "`<id>.json`. Approvals were clicked by the script: R2 and R3 approved, any other approval rejected.\n",
           "\n# Reference prompts R1-R7\n",
           "Run one after the other as guest G101 in room 305, hostel clock 2026-11-28 08:30, "
           "starting from fresh mock data.\n"]

# R1-R7 run one after the other on the same data, like one guest's morning
os.environ["HOSTEL_NOW"] = CLOCK
mcp_server.reset_data()
for case_id, tests, messages, approve in PROMPTS:
    print(f"\n===== {case_id}: {tests} =====")
    turns = run_case(messages, approve)
    (OUT / f"{case_id}.json").write_text(json.dumps(turns, indent=2, ensure_ascii=False))
    summary += summary_lines(case_id, tests, turns)

mcp_server.reset_data()
(OUT / "summary.md").write_text("\n".join(summary), encoding="utf-8")
print(f"\nSaved to {OUT}")
