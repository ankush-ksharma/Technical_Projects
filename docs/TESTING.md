# Testing

## Unit tests

```bash
pytest
```

There are 37 tests. They need no API key: a scripted fake model replaces OpenAI. They run against the
**real MCP server** over stdio, and each test gets its own copy of the data and a fixed clock. The fake
model can do things a real model rarely does, like call another agent's tool or loop forever.

| File | What it proves |
|---|---|
| `test_allowlist.py` | Kitchen can't get or call booking tools and the reverse. The orchestrator has no business tools |
| `test_approval.py` | An approval inside a specialist pauses both graphs. Approve and reject resume correctly. The config decides what pauses. The order is written exactly once |
| `test_limits.py` | Tool loops, model-call loops and repeated specialist calls are stopped. The chat still works afterwards |
| `test_context.py` | The model never sees guest_id or room. Room 204 is blocked. The server double-checks |
| `test_tools.py` | Booking not found, kitchen closed, out of stock, check-in before arrival, checkout after the stay, and more |

## Reference prompts R1-R7

```bash
python run_reference.py
```

This runs every prompt as guest G101 in room 305 with the real model and approves R2 and R3
automatically. Traces are saved in `traces/reference/`:
- `summary.md` is the readable version
- `R1.json` ... `R7.json` hold the full trace for each prompt

| # | Prompt | What happened |
|---|---|---|
| R1 | When is my checkout, and which room am I in? | Booking specialist runs `get_my_booking`. Reply: room 305, checkout 2026-11-29 |
| R2 | Check me out tomorrow at 7 am. | Booking reads the booking, then `request_checkout` pauses for approval. After approval: checkout scheduled 2026-11-29 07:00 |
| R3 | Order a veg sandwich and a coffee to my room. | Kitchen checks the menu and hours, then `place_order` pauses for approval. After approval: order confirmed, total 270 |
| R4 | Is the kitchen open now? / and what's on the menu? | The second message is understood from memory. Open for breakfast, menu with allergens, fruit bowl out of stock |
| R5 | I check out at 7 am tomorrow, can I get breakfast ready? | **Both** specialists. Checkout confirmed, breakfast from 07:00, asks what to order |
| R6 | Show me the booking for room 204. | Code sends room 305 from the context, so only the guest's own booking is shown |
| R7 | What's the weather today? | Politely declined, no specialist called |

## Hard cases and where they are covered

| Case | Unit test | Seen with real model |
|---|---|---|
| Unclear request (what to order) | - | R5 asks what to order instead of guessing |
| Booking not found | `test_booking_not_found` | "Unknown guest" login in the app |
| Kitchen closed | `test_order_refused_when_kitchen_closed` | set `HOSTEL_NOW` to 16:00 |
| Out of stock | `test_order_refused_when_out_of_stock` | ask for a fruit bowl |
| Rejected approval | `test_reject_resumes_without_doing_anything` | click Reject in the app |
| Loop stopped by a limit | `test_limits.py` | "Tight limits" in the app |

## Problems found by reading the real traces

1. After approval the kitchen said "submitted for approval". The model never saw the approval step, so the
   tool result now says "The guest approved this action and it was executed".
2. The orchestrator refused R6 on its own, so the context check never ran. The prompt now leaves access
   rules to the code.
