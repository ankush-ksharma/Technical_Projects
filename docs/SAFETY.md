# Safety in code

Everything here is enforced in Python, not by asking the model in a prompt.

## Checks on every tool call

The tools node of each specialist (`run_tool` in `concierge/specialists.py`) runs these checks in order:

```mermaid
flowchart TD
    a["Model asks for a tool"] --> b{"In this specialist's allow-list?"}
    b -- "no" --> x1["Blocked: tool not allowed"]
    b -- "yes" --> c{"Model passed guest_id or room?"}
    c -- "yes" --> x2["Blocked: context can't be overridden"]
    c -- "no" --> d{"Within tool run limit?"}
    d -- "no" --> x3["Request stopped with a limit message"]
    d -- "yes" --> e{"Tool listed in approval.yaml?"}
    e -- "yes" --> p["interrupt(): wait for the guest"]
    p -- "rejected" --> x4["Nothing changed, model told the guest rejected"]
    p -- "approved" --> f
    e -- "no" --> f["Add guest_id + room from context, call the MCP tool"]
    f --> g["MCP server checks business rules"]
```

## 1. Tool allow-lists

```python
# concierge/specialists.py
BOOKING_TOOLS = {"get_my_booking", "request_checkin", "request_checkout"}
KITCHEN_TOOLS = {"get_menu", "kitchen_status", "place_order"}
```

- Only these tools are loaded from the MCP server for each specialist, so the model never even sees the
  other specialist's tools.
- If a model asks for a tool outside its list anyway, the tools node refuses it.
- The orchestrator has only `ask_booking_specialist` and `ask_kitchen_specialist`.
- Tests: `tests/test_allowlist.py`. The kitchen can't get or call `request_checkout`, the booking specialist
  can't get or call `place_order`, and the orchestrator can't call business tools.

## 2. Human approval

`config/approval.yaml` decides which tools pause:

```yaml
require_approval:
  - request_checkin
  - request_checkout
  - place_order
```

```mermaid
sequenceDiagram
    actor Guest
    participant App as Streamlit app
    participant Orch as Orchestrator graph
    participant Kit as Kitchen graph
    participant MCP as MCP server

    Guest->>App: Order a veg sandwich and a coffee
    App->>Orch: new message
    Orch->>Kit: ask_kitchen_specialist(instruction)
    Kit->>MCP: get_menu, kitchen_status
    MCP-->>Kit: items in stock, kitchen open
    Kit->>Kit: place_order needs approval, interrupt()
    Kit-->>App: whole conversation paused and saved
    App->>Guest: Approve or Reject? (chat input disabled)
    Guest->>App: Approve
    App->>Orch: Command(resume=True)
    Orch->>Kit: resumes at the same tool call
    Kit->>MCP: place_order(items, guest_id, room)
    MCP-->>Kit: ok, ORD-001, total 270
    Kit-->>Orch: order placed
    Orch-->>App: final reply
    App->>Guest: Your order is confirmed
```

How it works:
- The specialist graph is invoked inside the orchestrator's `specialists` node and inherits the orchestrator's
  checkpointer. An `interrupt()` in the specialist therefore pauses **both** graphs.
- `Concierge.decide(True/False)` resumes with `Command(resume=...)`. The specialist continues at the same tool
  call. Its model is not called again, and the order is placed once.
- On reject, the model gets "The guest rejected this action. Nothing was changed." as the tool result, and
  the guest gets told plainly.
- On resume, LangGraph re-runs the interrupted node from the top. So nothing with a side effect happens before
  `interrupt()`, and the tools node handles one call per step.
- Tests: `tests/test_approval.py` (pause, approve, reject, config-driven, order written exactly once).

## 3. Context object (extra credit)

- `Concierge(ctx={"guest_id": "G101", "room": "305"})` gets these values from the app login.
- `guest_id` and `room` are **removed from the tool schemas** the model sees (`to_openai_tool`), so the model
  has no way to pass them.
- The tools node adds them from the context before calling MCP.
- If a model passes them anyway, the call is blocked.
- The MCP server checks again that guest and room belong together.

R6 ("Show me the booking for room 204") shows this. The specialist calls `get_my_booking`, the code sends
`{"guest_id": "G101", "room": "305"}`, and only room 305's booking comes back.
Tests: `tests/test_context.py`.

## 4. Limits

`config/limits.yaml`, counted per guest message:

| Limit | Value |
|---|---|
| model calls: orchestrator / booking / kitchen | 5 each |
| runs per tool (default) | 3 |
| `ask_booking_specialist`, `ask_kitchen_specialist` | 2 each |

When a limit is hit, the request stops with a message like
`Stopped: 'get_menu' reached its limit of 3 runs for this request.` The history is closed off properly, so
the next message works. `limits_demo.yaml` has tighter limits for the demo. Tests: `tests/test_limits.py`.

## 5. Business rules

The MCP tools refuse actions that don't fit, whatever the model says. Examples: the kitchen is closed, an item
is out of stock, a guest checks in before arrival or checks out twice. Each case returns
`{"ok": false, "error": "..."}`, which is shown as a clear reply. Tests: `tests/test_tools.py`.

## Why the system prompt is not enough

A prompt only asks the model. Prompt injection, a confusing message or a plain model error can skip it, and
nothing would notice. Here the code that runs the tool is the code that stops it, and the model can't
reach the parts it shouldn't.
