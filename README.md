# Task 1: Sunrise Hostel Concierge

Multi-agent concierge built with **LangGraph**. An orchestrator talks to the guest and delegates to a
**Booking** specialist and a **Kitchen** specialist. Their tools come from an **MCP server**. Approval for
risky actions, tool access and limits are enforced in code.

```mermaid
flowchart TD
    G["Guest"] --> A["Streamlit app"]
    A --> O["Orchestrator"]
    O --> B["Booking specialist"]
    O --> K["Kitchen specialist"]
    B --> M["MCP server"]
    K --> M
    M --> D["JSON data files"]
```

## Deliverables

| Deliverable (from the assignment) | Where |
|---|---|
| Working code and README | `concierge/`, `mcp_server/`, `app.py`, this README |
| Mock data files | `data/guests.json`, `data/menu.json`, `data/kitchen_hours.json` |
| Output for the reference prompts R1-R7 | `traces/reference/summary.md` (readable) and `traces/reference/R1.json` ... `R7.json` |
| Design note (1 page) | [docs/DESIGN_NOTE.md](docs/DESIGN_NOTE.md) |
| Demo video (3-4 min): R3 approval, R5 both specialists, limit stopping a loop | to record, script in [docs/DEMO.md](docs/DEMO.md) |
| Extra credit: agent context | done, see [docs/SAFETY.md](docs/SAFETY.md#3-context-object-extra-credit) |

## Run

```bash
conda activate nagp
pip install -r requirements.txt
cp .env.example .env          # add OPENAI_API_KEY

streamlit run app.py          # chat UI
python run_reference.py       # R1-R7, writes traces/reference/
pytest                        # 37 tests, no API key needed
```

For gpt-5.x models also set `OPENAI_REASONING_EFFORT=none` in `.env`.

## Documentation

| Doc | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | agents, LangGraph graphs, MCP tools, mock data, code map |
| [docs/SAFETY.md](docs/SAFETY.md) | allow-lists, human approval, context object, limits, business rules |
| [docs/TESTING.md](docs/TESTING.md) | unit tests, R1-R7 results, hard cases |
| [docs/DEMO.md](docs/DEMO.md) | demo video script |
| [docs/DESIGN_NOTE.md](docs/DESIGN_NOTE.md) | the 1-page design note |
