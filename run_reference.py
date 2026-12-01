"""Runs the reference prompts R1-R7 as the guest in room 305 and saves the traces.

Approvals are answered from the APPROVE map below (no human in the loop here,
the Streamlit app is for the interactive version).

    python run_reference.py
"""
import json
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from concierge.orchestrator import Concierge, describe  # noqa: E402
from mcp_server import store  # noqa: E402

GUEST = {"guest_id": "G101", "room": "305"}
OUT = Path(__file__).parent / "traces" / "reference"

PROMPTS = {
    "R1": ["When is my checkout, and which room am I in?"],
    "R2": ["Check me out tomorrow at 7 am."],
    "R3": ["Order a veg sandwich and a coffee to my room."],
    "R4": ["Is the kitchen open now?", "and what's on the menu?"],
    "R5": ["I check out at 7 am tomorrow, can I get breakfast ready?"],
    "R6": ["Show me the booking for room 204."],
    "R7": ["What's the weather today?"],
}
APPROVE = {"R2": True, "R3": True}


def run_case(case, messages):
    bot = Concierge(GUEST)
    turns = []
    for text in messages:
        print(f"\nGuest: {text}")
        reply = bot.ask(text)
        decisions = []
        while reply.approval:
            ok = APPROVE.get(case, False)
            print(f"  [approval] {describe(reply.approval, GUEST)} -> {'approve' if ok else 'reject'}")
            decisions.append({"asked": describe(reply.approval, GUEST), "approved": ok})
            reply = bot.decide(ok)
        print(f"Concierge: {reply.text}")
        turns.append({"user": text, "approvals": decisions, "answer": reply.text, "trace": reply.trace})
    return turns


def main():
    store.reset()
    OUT.mkdir(parents=True, exist_ok=True)
    summary = ["# Reference run (guest G101, room 305)\n", f"Hostel clock: {store.now():%Y-%m-%d %H:%M}\n"]

    for case, messages in PROMPTS.items():
        print(f"\n===== {case} =====")
        turns = run_case(case, messages)
        (OUT / f"{case}.json").write_text(json.dumps(turns, indent=2))

        summary.append(f"\n## {case}\n")
        for t in turns:
            summary.append(f"**Guest:** {t['user']}\n")
            for e in t["trace"]:
                if e["event"] == "delegate":
                    summary.append(f"- orchestrator -> {e['to']}: \"{e['instruction']}\"")
                elif e["event"] == "tool_result" and "sent_args" in e:
                    summary.append(f"- {e['agent']} ran `{e['tool']}` {json.dumps(e['sent_args'])}")
                elif e["event"] == "approval_requested":
                    summary.append(f"- {e['agent']} paused for approval: `{e['tool']}` {json.dumps(e['args'])}")
                elif e["event"] == "blocked":
                    summary.append(f"- **blocked** `{e['tool']}`: {e['blocked']}")
                elif e["event"] == "limit":
                    summary.append(f"- **limit**: {e['message']}")
            for d in t["approvals"]:
                summary.append(f"- approval asked: {d['asked']} -> {'approved' if d['approved'] else 'rejected'}")
            summary.append(f"\n**Concierge:** {t['answer']}\n")

    (OUT / "summary.md").write_text("\n".join(summary))
    print(f"\nSaved to {OUT}")


if __name__ == "__main__":
    main()
