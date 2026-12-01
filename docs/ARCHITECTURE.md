# Architecture

## Overview

The guest only talks to the **orchestrator**. The orchestrator has no business tools. It delegates to the
**Booking** and **Kitchen** specialists, which it calls like tools. The specialists get their tools from an
**MCP server**. The app passes the logged-in guest's id and room as a **context** object, and code
injects it into every tool call.

```mermaid
flowchart LR
    guest(["Guest"]) <--> app["Streamlit app<br/>knows guest_id + room"]
    app <--> orch

    subgraph agents ["LangGraph agents"]
        orch["Orchestrator<br/>keeps chat history<br/>no business tools"]
        booking["Booking specialist"]
        kitchen["Kitchen specialist"]
        orch -- "ask_booking_specialist" --> booking
        orch -- "ask_kitchen_specialist" --> kitchen
    end

    subgraph server ["MCP server (stdio)"]
        bt["get_my_booking<br/>request_checkin *<br/>request_checkout *"]
        kt["get_menu<br/>kitchen_status<br/>place_order *"]
    end

    booking -- "MCP client" --> bt
    kitchen -- "MCP client" --> kt
    bt --> data[("data/*.json")]
    kt --> data

    ctx{{"Context: guest_id, room"}} -. "injected by code" .-> booking
    ctx -. "injected by code" .-> kitchen
```

`*` = needs guest approval (listed in `config/approval.yaml`).

## The LangGraph graphs

Both levels use the same shape: a model node, and a tools node that runs **one** tool call per step.
For the orchestrator, the "tools" are the two specialist graphs.

```mermaid
flowchart TB
    subgraph og ["Orchestrator graph"]
        direction LR
        s1(("start")) --> o["orchestrator<br/>model call"]
        o -- "tool calls" --> sp["specialists<br/>runs one specialist"]
        sp -- "more calls" --> sp
        sp -- "results" --> o
        o -- "final answer" --> e1(("end"))
        sp -- "limit hit" --> e1
    end

    subgraph sg ["Specialist graph"]
        direction LR
        s2(("start")) --> a["booking / kitchen<br/>model call"]
        a -- "tool calls" --> t["tools node<br/>one MCP call per step"]
        t -- "more calls" --> t
        t -- "results" --> a
        a -- "answer" --> e2(("end"))
        t -- "limit hit" --> e2
    end
```

The `specialists` node calls `specialist_graph.invoke({"messages": [instruction]})`. The specialist starts
with only that instruction and never sees the chat.

| LangGraph feature | Used for |
|---|---|
| `StateGraph` + `AgentState` (messages, usage, stopped) | both graphs |
| `InMemorySaver` checkpointer, one `thread_id` per session | orchestrator's short-term memory |
| `interrupt()` / `Command(resume=...)` | human approval (see [SAFETY.md](SAFETY.md)) |
| `stream(..., subgraphs=True)` | the trace shown in the UI and saved for R1-R7 |

## A request that needs both specialists (R5)

```mermaid
sequenceDiagram
    actor Guest
    participant Orch as Orchestrator
    participant Book as Booking specialist
    participant Kit as Kitchen specialist

    Guest->>Orch: I check out at 7 am tomorrow, can I get breakfast ready?
    Note over Orch: works out tomorrow = 2026-11-29 and writes complete instructions
    Orch->>Book: Confirm checkout details for 2026-11-29 07:00
    Book-->>Orch: checkout 2026-11-29 07:00, checked in
    Orch->>Kit: Breakfast options and kitchen status at 2026-11-29 07:00
    Kit-->>Orch: breakfast from 07:00, menu, fruit bowl out of stock
    Orch-->>Guest: one combined answer, then asks what to order
```

## MCP tools

| Specialist | Tool | Approval | Business rules (checked in the server) |
|---|---|---|---|
| Booking | `get_my_booking` | no | booking must belong to this guest + room |
| Booking | `request_checkin` | yes | status `booked`, stay has started |
| Booking | `request_checkout` | yes | status `checked-in`, time not past, not after the stay ends |
| Kitchen | `get_menu` | no | - |
| Kitchen | `kitchen_status` | no | - |
| Kitchen | `place_order` | yes | guest checked in, kitchen open at delivery time, items in stock |

The specialists are MCP clients (`concierge/mcp_client.py`). They start the server over stdio, list its
tools and keep only their own (see [SAFETY.md](SAFETY.md)).

## Mock data

| File | Contents |
|---|---|
| `data/guests.json` | 5 guests: G101 room 305 checked in (the demo guest), G102 room 204, G103 checked out, G104 not arrived yet, G105 arriving today |
| `data/menu.json` | 7 items. Fruit Bowl has stock 0, Peanut Butter Toast contains peanuts |
| `data/kitchen_hours.json` | breakfast 07:00-10:30, lunch 12:00-15:00, dinner 19:00-22:30 |
| `data/orders.json` | empty, orders are added here |

The server works on a copy in `data/runtime/`, so "Reset demo data" in the app restores the originals.
`HOSTEL_NOW` in `.env` fixes the clock (2026-11-28 08:30) so the demo is repeatable.

## Code map

| File | What |
|---|---|
| `app.py` | Streamlit UI, simulated login, approval box, trace |
| `concierge/orchestrator.py` | orchestrator graph, `Concierge` session (ask / decide / trace) |
| `concierge/specialists.py` | allow-lists, MCP tools to OpenAI schemas, specialist graph |
| `concierge/state.py` | graph state and helpers |
| `concierge/limits.py` | limit counters |
| `concierge/mcp_client.py` | MCP stdio client |
| `concierge/llm.py` | ChatOpenAI wrapper |
| `concierge/prompts.py` | the three system prompts |
| `mcp_server/server.py` | the 6 MCP tools |
| `mcp_server/store.py` | JSON file store and clock |
| `config/*.yaml` | approval list, limits, tight demo limits |
| `run_reference.py` | runs R1-R7 and saves traces |
