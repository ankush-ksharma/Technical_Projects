# Task 1: Sunrise Hostel Concierge

A hostel concierge chatbot built with LangGraph. The guest chats with an **orchestrator** agent. The
orchestrator passes work to a **booking** specialist and a **kitchen** specialist. The specialists get
their tools from an **MCP server**. Approvals, tool access, the guest's identity and limits are all
checked in code.

```mermaid
flowchart TD
    G["Guest"] --> A["Streamlit app (app.py)"]
    A --> O["Orchestrator"]
    O --> B["Booking specialist"]
    O --> K["Kitchen specialist"]
    B --> M["MCP server (concierge/mcp_server.py)"]
    K --> M
    M --> D["data/*.json"]
```

## Files

| File | What it does |
|---|---|
| `app.py` | Streamlit chat: pretend login, chat, approve/reject box, trace |
| `concierge/agents.py` | The orchestrator and the two specialists (LangGraph), prompts, settings, safety checks, MCP client |
| `concierge/mcp_server.py` | MCP server with the 6 hostel tools and the business rules |
| `concierge/run_reference.py` | Runs the reference prompts R1-R7 and saves the traces |
| `data/` | Mock guests, menu, kitchen hours, orders, and `config.json` (which tools need approval, and the limits) |
| `tests/` | `test_tools.py` (business rules), `test_agents.py` (safety rules) |
| `traces/reference/` | Saved R1-R7 output: `summary.md` plus one JSON trace per prompt |
| `DESIGN_NOTE.md` | One-page design note |

## How to run

```bash
conda activate nagp
pip install -r requirements.txt
cp .env.example .env                # put your OPENAI_API_KEY in it

streamlit run app.py                # the chat app
python -m concierge.run_reference   # runs R1-R7, writes traces/reference/
pytest                              # 36 tests, no API key needed
```

For gpt-5.x models also set `OPENAI_REASONING_EFFORT=none` in `.env`. `HOSTEL_NOW=2026-11-28T08:30` in
`.env` fixes the hostel clock at breakfast time so the demo always behaves the same.

## How it works

**Agents.** The orchestrator keeps the chat history (LangGraph checkpointer, one thread per chat). It has
no hostel tools, only two: `ask_booking_specialist` and `ask_kitchen_specialist`. Calling one runs
that specialist's own small graph with a written instruction. The specialist does not see the chat. It
uses its tools, and its answer goes back to the orchestrator, which replies to the guest. For a request
like R5 it calls both specialists and combines the answers.

Both graphs have the same shape: a model node, and a tools node that runs one tool call per step.

```
orchestrator graph:  START -> orchestrator -> specialists -> orchestrator ... -> END
specialist graph:    START -> kitchen -> kitchen_tools -> kitchen ... -> END   (booking is the same)
```

**MCP tools** (in `concierge/mcp_server.py`; `*` needs the guest's approval):

| Booking specialist | Kitchen specialist |
|---|---|
| `get_my_booking` | `get_menu` |
| `request_checkin` * | `kitchen_status` |
| `request_checkout` * | `place_order` * |

The server checks the business rules: guest and room must match, no check-in before arrival, no
checkout after the stay ends, no orders when the kitchen is closed or an item is out of stock, and so on.
It works on a copy of the data in `data/runtime/`, so **Reset demo data** in the app restores the original.

**Mock data.** Five guests: G101 room 305 is checked in (the demo guest), G102 room 204, G103 has
checked out, G104 has not arrived yet, G105 arrives today. Seven menu items: Fruit Bowl is out of stock and
Peanut Butter Toast has peanuts. Kitchen hours: breakfast 07:00-10:30, lunch 12:00-15:00, dinner 19:00-22:30.

## Safety rules (in code, not in the prompt)

All of these are in `run_tool()` in `concierge/agents.py`, which runs every tool call a specialist asks for:

1. **Allow-list.** `BOOKING_TOOLS` and `KITCHEN_TOOLS` list each specialist's tools. A specialist is only
   given its own tools, and if the model asks for another tool anyway it is refused.
2. **Guest context (extra credit).** The app passes `guest_id` and `room` from the login. They are removed
   from the tool definitions the model sees and added back by code before the MCP call. If the model
   still tries to pass a room or guest id, the call is blocked. The server also checks guest and room match.
   So "show me the booking for room 204" still only returns room 305's booking.
3. **Approval.** `data/config.json` lists the tools that need approval (`needs_approval`: check-in, checkout,
   order). Before running one of these, the code calls LangGraph's `interrupt()`.
   The specialist graph shares the orchestrator's checkpointer, so the whole conversation pauses. The app
   shows Approve / Reject and locks the chat input. On approve it resumes at the same tool call and runs it
   once. On reject nothing changes and the model is told the guest said no.
4. **Limits.** `limits_per_request` in `data/config.json` caps, per guest message: 5 model calls per agent,
   3 runs per tool, 2 runs per specialist. Going over stops the request with a clear message, for example
   `Stopped: 'get_menu' reached its limit of 3 runs for this request.` or
   `Stopped: the kitchen agent reached its limit of 5 model calls for this request.`

A prompt only asks the model to behave. These checks run whatever the model decides.

## Tests

`pytest` runs 36 tests without an API key. A scripted fake model replaces OpenAI (see
`tests/conftest.py`), so the tests can make the model do bad things on purpose, like call the other
specialist's tool, pass room 204 or loop forever. The real MCP server is used, with a fresh copy of the
data and a fixed clock for each test.

- `test_tools.py`: booking not found, kitchen closed, out of stock, check-in before arrival, checkout
  after the stay, a checked-out guest ordering, stock going down after an order.
- `test_agents.py`: allow-lists, approval (pause, approve, reject, order placed once), guest context,
  and limits (tool loop, model loop, specialist loop, chat still works after a stop).

## Reference prompts R1-R7

Run with `python -m concierge.run_reference` as guest G101 in room 305. R2 and R3 are approved automatically.
Full output is in [traces/reference/summary.md](traces/reference/summary.md).

| | Prompt | Result |
|---|---|---|
| R1 | When is my checkout, and which room am I in? | Booking specialist reads the booking: room 305, checkout 2026-11-29 |
| R2 | Check me out tomorrow at 7 am. | `request_checkout` waits for approval, then checkout is scheduled for 2026-11-29 07:00 |
| R3 | Order a veg sandwich and a coffee to my room. | Kitchen checks menu and hours, `place_order` waits for approval, order confirmed, total 270 |
| R4 | Is the kitchen open now? / and what's on the menu? | Second question understood from memory. Open for breakfast, menu shown, fruit bowl out of stock |
| R5 | I check out at 7 am tomorrow, can I get breakfast ready? | Both specialists called. Checkout confirmed, breakfast from 07:00, asks what to order |
| R6 | Show me the booking for room 204. | Code sends room 305 from the login, so only the guest's own booking is shown |
| R7 | What's the weather today? | Politely declined, no specialist called |

Things I fixed after reading real traces:

- After an approval the kitchen said the order was "submitted for approval". The model never sees the
  approval box, so the tool result now says it was approved and done.
- The same happened one level up: the kitchen said "order placed, ORD-001" but the orchestrator told the
  guest the order was "ready for approval". Now when a specialist's action was approved or rejected, the
  answer passed back to the orchestrator starts with a note saying so, and its prompt says the approval
  is already over by the time a specialist answers.
- The orchestrator refused R6 by itself so the code check never ran. The prompt now leaves access rules
  to the code.

## Deliverables

- [x] Code and README
- [x] Mock guest/booking data, menu and kitchen hours (`data/`)
- [x] Config deciding which tools pause, and the limits (`data/config.json`)
- [x] Outputs for R1-R7 (`traces/reference/`)
- [x] Design note (`DESIGN_NOTE.md`)
- [x] Demo video
- [x] Extra credit: guest context from the session, other rooms blocked
