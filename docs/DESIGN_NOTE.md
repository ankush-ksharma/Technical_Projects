# Design note

## 1. Why an orchestrator with two specialists?

A single agent with six tools would work for this small hostel. I still split it up because each part then
has a narrower job and fewer things it is able to do. The kitchen agent physically cannot check anyone out,
because it never receives that tool. Each specialist prompt only has to cover its own rules, and the
orchestrator only has to understand the guest and decide who to ask. Each specialist starts with an empty
history on every call, so it can't be confused by earlier chat. It also can't be steered by something the
guest said three messages ago. The cost is more model calls per request and a bit more latency.

Delegation happens in the `specialists` node of the orchestrator graph (`call_specialist` in
`concierge/orchestrator.py`). The orchestrator model's only tools are `ask_booking_specialist` and
`ask_kitchen_specialist`. When it calls one, that node invokes the matching specialist graph with the
instruction as the only message and returns the specialist's answer as the tool result. Since the
specialists don't see the chat, the orchestrator has to write complete instructions. The R5 trace shows
this, e.g. "checking out at 2026-11-29 07:00".

## 2. Approval and tool access in code

All of this is in the specialist's tools node (`run_tool` in `concierge/specialists.py`):
- **Allow-list:** `BOOKING_TOOLS` and `KITCHEN_TOOLS` filter what is loaded from the MCP server, so the
  model only sees its own tools. The node also refuses any tool name outside the list, so a made-up or
  injected tool name never reaches the server. The orchestrator node does the same for anything that is not
  a specialist.
- **Approval:** `config/approval.yaml` lists the gated tools. For those, the node calls LangGraph's
  `interrupt()` before running anything. The specialist graph inherits the orchestrator's checkpointer, so
  the whole conversation is saved and paused. The app shows Approve/Reject and disables the chat input.
  `Concierge.decide()` resumes with `Command(resume=True/False)`. A reject returns "guest rejected, nothing
  changed" to the model as the tool result.
- **Context:** guest id and room come from the app session. They are removed from the tool schemas, so
  the model never sees those parameters, and the node fills them in. If the model passes them anyway, the
  call is blocked. The server checks again that guest and room belong together.
- **Business rules** (closed kitchen, stock, wrong booking status) are checked in the MCP tools.

A system prompt is only a request to the model. A prompt injection, a confusing message or plain model error
can ignore it, and nothing would notice. In R6 the model doesn't refuse "room 204" because of a prompt. It has
no way to ask for room 204, so it can only ever get room 305's booking. The same applies to approval: the
model cannot skip it, because the code that runs the tool is the one that stops.

## 3. Testing the hard cases

The tests (`pytest`, 37 tests) use a scripted fake model and the real MCP server over stdio. Each test gets
its own copy of the data and a fixed clock. The fake model can do things a real model rarely does on
purpose, like call another agent's tool or loop forever.

| Case | Test |
|---|---|
| Kitchen can't get or call booking tools and the reverse, orchestrator has no business tools | `test_allowlist.py` |
| Approval in a specialist pauses both graphs, approve/reject resume, config decides, order placed once | `test_approval.py` |
| Tool loop, model call loop and repeated specialist calls are stopped, chat still works after | `test_limits.py` |
| Model never sees guest_id/room, passing room 204 is blocked, server double-checks | `test_context.py` |
| Booking not found, kitchen closed, out of stock, check-in before arrival, checkout after stay | `test_tools.py` |

On top of that I ran R1-R7 with the real model (`run_reference.py`, traces in `traces/reference/`) and
read each trace. This found two real problems that the unit tests could not. First, after approval the kitchen agent said
"submitted for approval" because it never saw the approval step. The tool result now says the guest approved
it. Second, the orchestrator was refusing R6 by itself, so the context check was never exercised. The prompt
now leaves access control to the code.

One LangGraph detail I had to handle: on resume, the node that called `interrupt()` runs again from the top.
So nothing with a side effect may happen before `interrupt()`, and the tools node runs only one tool call
per step. A test checks that an approved order is written exactly once.
