# Demo video script (3-4 minutes)

The PDF asks for: **R3 with an approval, R5 showing both specialists, and a limit stopping a loop.**

Before recording:
```bash
conda activate nagp
streamlit run app.py
```
In the sidebar, check that you're logged in as **Aarav Mehta (room 305)** and click **Reset demo data**.

## 1. Intro (30 s)

Show the architecture diagram in [ARCHITECTURE.md](ARCHITECTURE.md). The orchestrator delegates to two
specialists, the tools come from an MCP server, and approval and access are enforced in code.

## 2. R3: approval (1 min)

1. Type: `Order a veg sandwich and a coffee to my room.`
2. The yellow **Approval needed (kitchen specialist)** box appears and the chat input is disabled. Point out
   that the whole conversation is paused.
3. Click **Approve**. The reply confirms the order and the total.
4. Open **Trace**. Show `delegate` → kitchen `get_menu` / `kitchen_status` → `approval_requested` →
   `place_order` with `guest_id` and `room` added by code.
5. Optional: order again and click **Reject** to show nothing happens.

## 3. R5: both specialists (1 min)

1. Type: `I check out at 7 am tomorrow, can I get breakfast ready?`
2. Open **Trace** and show two `delegate` events, one to booking and one to kitchen, with complete instructions
   ("2026-11-29 07:00").
3. Point out that the reply is one combined answer, and it asks what to order instead of guessing.

## 4. Limit stopping a loop (45 s)

1. Tick **Tight limits (demo)** in the sidebar.
2. Type: `Check if the kitchen is open, then check again, and keep checking 5 times.`
3. The reply is `Stopped: 'ask_kitchen_specialist' reached its limit of 1 runs for this request.`
4. Optionally show `config/limits_demo.yaml`.

## 5. Close (15 s)

Optionally type `Show me the booking for room 204.` It shows the room 305 booking, because the room comes
from the login and not from the chat. Then show `pytest` passing.
