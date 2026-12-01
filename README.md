# Task 2: ShopNow Incident Router (n8n)

An n8n workflow that tells a front-desk support agent **which team should handle a production incident and
what to do first**. It masks personal data, adds severity and urgency, and asks an AI agent that has two
Google Sheets tools. It then checks the answer against the sheet, retries at most twice, and returns a
plain-text summary.

```mermaid
flowchart TD
    A["Incident input"] --> B["Redact"]
    B --> C["Enrich"]
    C --> D["AI Agent with 2 sheet tools"]
    D --> E{"Checks OK?"}
    E -->|yes| F["Validate"]
    F --> G["Final summary"]
    E -->|no| H{"Retries left?"}
    H -->|yes| D
    H -->|no| I["Manual routing"]
```

## Deliverables

| Deliverable (from the assignment) | Where |
|---|---|
| JSON export of the workflow | `workflow/incident_router.json` |
| Short demo video | to record, script in [docs/DEMO.md](docs/DEMO.md) |

What's in the workflow:

| Assignment step | Node(s) |
|---|---|
| 1. Input collection (Manual Trigger) | Start, Incident Input |
| 2. Redact sensitive text (Code) | Redact Sensitive Text |
| 3. Context enrichment (severity_hint, urgency) | Enrich Context |
| 4. Agent with Team Directory and Incident History tools | Incident Routing Agent, `team_directory`, `incident_history` |
| 5. Output checks and bounded retry | Check Agent Output, Checks Passed?, Retries Left?, Needs Manual Routing |
| 6. Decision validation | Validate Decision |
| 7. Final human-readable output | Final Summary |

## Run

First time (details in [docs/SETUP.md](docs/SETUP.md)):
1. Create the Google Sheet from `sheets/*.csv` and a service account key `service-account.json`.
2. `cp .env.example .env` and fill it in.
3. `./setup.sh`, then open http://localhost:5678.

After that:
```bash
docker-compose up -d     # start
docker-compose stop      # stop
```

## Documentation

| Doc | Contents |
|---|---|
| [docs/WORKFLOW.md](docs/WORKFLOW.md) | every node, redaction, thresholds, agent, checks, retry, validation |
| [docs/SETUP.md](docs/SETUP.md) | Google Sheet, service account, `.env`, Docker, troubleshooting |
| [docs/DEMO.md](docs/DEMO.md) | demo video script, test inputs, tested results |
