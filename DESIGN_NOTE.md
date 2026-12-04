# Design note

## 1. Why an orchestrator and two specialists?

The guest only talks to the orchestrator. It keeps the chat history, decides which specialist to ask,
and combines their answers into one reply. The booking and kitchen specialists each have their own job and
their own tools. The orchestrator calls them like tools (`ask_booking_specialist`,
`ask_kitchen_specialist`) and sends each one a complete instruction instead of the whole chat.

Delegation happens in `run_specialist()` in `concierge/agents.py`. When the orchestrator model calls
`ask_booking_specialist` or `ask_kitchen_specialist`, that function runs the matching specialist graph,
giving it only the instruction, and returns the specialist's answer as the tool result.

One agent could run an app this small. I split it so the booking tools and kitchen tools are kept apart,
and the kitchen agent can never touch a booking. The cost is extra model calls and a slower reply.

## 2. How are approval and access enforced?

Every tool call a specialist makes goes through `run_tool()` in `concierge/agents.py`:

- **Tool access:** each specialist is only given the tools in its allow-list (`BOOKING_TOOLS`,
  `KITCHEN_TOOLS`). If the model asks for a tool outside the list, it is refused.
- **Guest context:** the app supplies the guest id and room from the login. They are hidden from the
  model's tool definitions and added by code. If the model tries to pass them, the call is blocked. The MCP
  server checks again that the guest and room belong together.
- **Approval:** `data/config.json` lists the tools that need approval (check-in, checkout, order). They call LangGraph's `interrupt()`
  before running. This pauses the whole conversation. The app shows Approve / Reject and resumes with the
  guest's answer.
- **Limits:** `data/config.json` also caps model calls per agent, runs per tool and runs per specialist for each guest
  message.

A system prompt alone is not enough because the model can misread it or ignore it. These checks run in
code before the tool does, so they don't depend on the model.

## 3. How were the hard cases tested?

The tests use a scripted fake model, the real MCP server, a fresh copy of the mock data and a fixed clock.
That way the unusual cases are repeatable and need no API key, and the fake model can deliberately break
the rules.

| Case | Test |
|---|---|
| Kitchen can't use booking tools and the other way round | `test_agents.py` (allow-lists) |
| Approval pauses and resumes, reject changes nothing, an order is placed only once | `test_agents.py` (approval) |
| Tool, model and specialist loops are stopped | `test_agents.py` (limits) |
| Guest and room can't be changed, room 204 isn't returned | `test_agents.py` (guest context) |
| Booking not found, kitchen closed, out of stock, invalid check-in/checkout | `test_tools.py` |

I also ran R1-R7 with the real model and saved the output in `traces/reference/`, including the
follow-up question (R4), the room 204 request (R6) and the off-topic question (R7).
