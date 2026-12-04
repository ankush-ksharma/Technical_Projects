# How the workflow works

The agent answers: **"Which team should handle this incident, and what should the front desk do first?"**

## Full workflow

```mermaid
flowchart TD
    start(["Manual Trigger"]) --> input["Incident Input (Set)"]
    chat(["Incident Chat (Chat Trigger)"]) --> parse["Parse Chat Message (Python)"]
    parse --> complete{"Details complete?"}
    complete -- "no" --> ask(["Ask For Details"])
    complete -- "yes" --> redact
    input --> redact["Redact Sensitive Text (Python)"]
    redact --> enrich["Enrich Context (Python)"]
    enrich --> lt[("Load Team Directory")]
    enrich --> lh[("Load Incident History")]
    enrich --> gather{{"Gather Context (Merge)"}}
    lt --> gather
    lh --> gather
    gather --> ai["Agent Input (Python)"]
    ai --> agent["Incident Routing Agent"]
    ai --> pair{{"Pair Answer (Merge)"}}
    agent --> pair
    pair --> check["Check Agent Output (Python)"]
    check --> ok{"Checks passed?"}
    ok -- "yes" --> validate["Validate Decision (Python)"]
    validate --> final(["Final Summary"])
    ok -- "no" --> left{"Retries left?"}
    left -- "yes, send reason back" --> ai
    left -- "no" --> manual(["Needs Manual Routing"])
```

The agent node has four sub-nodes: **OpenAI Chat Model**, the **team_directory** and **incident_history**
Google Sheets tools, and a **Structured Output Parser**.

## Each step

| Node | File | What it does |
|---|---|---|
| Incident Input | - | the 4 fields as a front-desk agent would type them (Manual Trigger path) |
| Incident Chat | - | chat page for the front desk (Chat Trigger path) |
| Parse Chat Message | `code/parse_chat.py` | reads the 4 fields from the chat message |
| Details Complete? | - | stops if a required field is missing |
| Ask For Details | `code/ask_for_details.py` | chat reply listing what is missing, with the format |
| Redact Sensitive Text | `code/redact.py` | masks emails, card numbers, API keys/tokens and phone numbers |
| Enrich Context | `code/enrich.py` | adds `severity_hint` and `urgency` |
| Load Team Directory / Incident History | - | reads both sheet tabs (used by the checks) |
| Gather Context | - | merges the incident and all sheet rows into one input |
| Agent Input | `code/agent_input.py` | builds the agent input. Counts `attempt` and adds the `feedback` on a retry |
| Incident Routing Agent | `prompts/` | picks the team and the first action using the two tools |
| Pair Answer | - | joins the agent's answer with its input |
| Check Agent Output | `code/check_output.py` | guardrail checks (below) |
| Validate Decision | `code/validate_decision.py` | action vs severity, tone vs urgency |
| Final Summary | `code/final_summary.py` | plain text for the front desk |
| Needs Manual Routing | `code/manual_routing.py` | message after 3 failed attempts |

## Two ways to start

- **Manual Trigger:** fill in **Incident Input** in the editor and click **Execute workflow**. This is the
  path the assignment asks for.
- **Front-desk chat:** the front desk opens the chat page (the URL is printed by `setup.sh`) and sends the
  report in one message:

  ```text
  What happened: Customers say checkout fails when they try to pay
  Error message: Something went wrong. Please try again later.
  Customers affected: about 300
  Minutes since first report: 25
  ```

  Labels are not case-sensitive, "Error message" is optional, and "1.5 hours" is read as 90 minutes. Lines
  without a known label are added to "What happened". If "What happened", "Customers affected" or
  "Minutes since first report" is missing, the chat asks for them and nothing is sent to the agent.
  Each message is a separate run; the chat does not remember earlier messages.

Both paths produce the same four fields and run the same steps. **Final Summary** and **Needs Manual
Routing** return the text in `summary` (shown in the editor) and in `output` (shown in the chat).

## 1. Redaction (guardrail)

| What | Example | Becomes |
|---|---|---|
| email | priya.sharma@gmail.com | `[EMAIL]` |
| card number (13-19 digits) | 4111 1111 1111 1111 | `[CARD NUMBER]` |
| token / API key (20+ letters and digits) | sk_live_51HxYz... | `[SECRET]` |
| phone or other number with 8+ digits | +91 98765 43210 | `[PHONE]` |

Short numbers like "error 502" or "500 users" are kept, because they help the routing.

## 2. Enrichment thresholds

```mermaid
flowchart LR
    u["users_affected text"] --> n["estimate a number"]
    n --> l{"count"}
    l -- "under 10" --> lo["low"]
    l -- "10 to 99" --> me["medium"]
    l -- "100 or more" --> hi["high"]
    lo --> m{"money involved?"}
    me --> m
    hi --> m
    m -- "yes" --> up["one level up, max high"]
    up --> sev(["severity_hint"])
    m -- "no" --> sev
    t["minutes_since_start"] --> tm{"minutes"}
    tm -- "under 15" --> nw(["new"])
    tm -- "15 to 60" --> og(["ongoing"])
    tm -- "over 60" --> pr(["prolonged"])
```

| Rule | Why |
|---|---|
| 100+ customers = high | the front desk only hears from some of the affected customers |
| money involved (payment, charged, refund, checkout, card) = one level higher | lost orders and double charges cost money and trust |
| "a handful" = 5, "dozens" = 50, "hundreds" = 200, "everyone" = 1000 | the field is free text |
| unclear text = 10 (medium) | an unclear report should not quietly become low |
| under 15 min new, 15-60 ongoing, over 60 prolonged | after 15 minutes it's not a blip; after an hour customers expect updates |

## 3. The agent

```mermaid
sequenceDiagram
    participant In as Agent Input
    participant Ag as Routing Agent
    participant TD as team_directory tool
    participant IH as incident_history tool

    In->>Ag: masked incident, severity_hint, urgency
    Ag->>TD: who owns this kind of problem?
    TD-->>Ag: teams with contacts and channels
    alt symptoms may have happened before
        Ag->>IH: search past incidents
        IH-->>Ag: e.g. INC-101
    else clearly a new kind of problem
        Note over Ag: skips incident history
    end
    Ag-->>In: JSON answer via the output parser
```

The system prompt (`prompts/system_prompt.md`) tells the agent:
- when to use each tool
- to pick exactly one team
- to cite the incident ID when there is a match, and to say "None" and never invent one when there isn't
- how the first action must match the severity, and the message tone the urgency

The output parser forces this JSON:
`primary_team, reason, matched_incident_id, first_action, on_call_contact, escalation_channel, customer_message, tone`.

## 4. Output checks and bounded retry (guardrail)

```mermaid
flowchart TD
    a["Agent answer"] --> c1{"Team name exact from Team Directory?"}
    c1 -- "yes" --> c2{"Contact and channel match that team?"}
    c2 -- "yes" --> c3{"Incident ID is None or real?"}
    c3 -- "yes" --> c4{"High severity but just monitor?"}
    c4 -- "no" --> pass(["Passed"])
    c1 -- "no" --> fail["Collect the reason"]
    c2 -- "no" --> fail
    c3 -- "no" --> fail
    c4 -- "yes" --> fail
    fail --> r{"attempt below 3?"}
    r -- "yes" --> retry["Send reason back to the agent"]
    r -- "no" --> manual(["Needs Manual Routing"])
```

The checks compare against the sheet data, not a hard-coded list. If the agent returns broken JSON, the
agent node continues on error and that counts as a failed check, not a crash.

## 5. Decision validation

| Severity | First action must |
|---|---|
| high | contact the on-call team and name its channel or email |
| medium | at least raise it with the team |
| low | not page anyone ("do not page" is understood as not paging) |

| Urgency | Customer message tone |
|---|---|
| new | calm or apologetic |
| ongoing | apologetic or urgent |
| prolonged | urgent |

Problems show up as "Please double-check" in the final summary.

## Google Sheet

```mermaid
erDiagram
    TEAM_DIRECTORY {
        string team
        string owns
        string typical_symptoms_reported
        string on_call_contact
        string escalation_channel
    }
    INCIDENT_HISTORY {
        string incident_id
        string symptoms_reported
        string resolving_team
        string root_cause
        string resolution
    }
    TEAM_DIRECTORY ||--o{ INCIDENT_HISTORY : "team = resolving_team"
```

4 teams (Payments backend, Catalog and search, Accounts and login, Orders and delivery) and 5 past incidents.
The data is in `sheets/*.csv`.

## Why Python needs Merge nodes

Python Code nodes in n8n can only read their own input (`_items`). Unlike JavaScript, they can't read other
nodes. So **Gather Context** brings the incident and both sheet tabs together, and **Pair Answer** puts the
agent's answer next to its input for the checks.
