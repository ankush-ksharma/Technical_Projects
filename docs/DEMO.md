# Demo video script (about 3 minutes)

Before recording, start n8n (`docker-compose up -d`), open http://localhost:5678 and open
**ShopNow Incident Router**.

## 1. Intro (20 s)

Show the canvas from left to right: input, redaction, enrichment, sheet loads, the agent with its two
sheet tools, the checks with the retry loop, and the final summary.

## 2. Checkout failure (1 min)

The default input is already this incident.

1. Click **Execute workflow**.
2. **Redact Sensitive Text**: the email and card number are now `[EMAIL]` and `[CARD NUMBER]`.
3. **Enrich Context**: `severity_hint = high`, `urgency = ongoing`.
4. **Incident Routing Agent** > Logs: it called **team_directory** and **incident_history**.
5. **Final Summary**: Payments backend, contact and channel from the sheet, past incident **INC-101**,
   "Checks: all passed".

## 3. Different problem, different team (40 s)

Open **Incident Input** and set:

| Field | Value |
|---|---|
| error_summary | `Customers say the search bar shows nothing, even for "shoes"` |
| specific_error | *(empty)* |
| users_affected | `a handful` |
| minutes_since_start | `5` |

Execute. **Final Summary** shows: Catalog and search, INC-094, low / new, "do not page".

## 4. No past incident (30 s)

| Field | Value |
|---|---|
| error_summary | `Customers can't save items to their wishlist, the heart button does nothing` |
| specific_error | *(empty)* |
| users_affected | `some` |
| minutes_since_start | `10` |

Execute. **Final Summary** says "No similar past incident found", so the agent did not invent one.

## 5. Retry and manual routing (40 s)

Prepare this once:
1. In the Google Sheet, duplicate `Team Directory` and rename the copy to `Team Directory Renamed`.
2. Change the team names in the copy.

In the demo:
1. Open **Load Team Directory** and select the sheet `Team Directory Renamed`.
2. Execute. The checks fail on every attempt, and after 3 attempts the run ends in **Needs Manual Routing**.
3. Show the **Check Agent Output** runs (1, 2, 3) with the reason that was sent back.
4. Set **Load Team Directory** back to `Team Directory`.

## More inputs to try

| error_summary | users_affected | minutes | Expected |
|---|---|---|---|
| A few people say they were charged twice for the same order | 3 | 40 | Payments backend, INC-087, medium (money) / ongoing |
| Nobody can log in, the OTP code never arrives. Customer called from +91 98765 43210 | everyone trying to log in | 95 | Accounts and login, INC-110, high / prolonged, phone masked |

## Tested results

All ran on n8n 2.49.8 with OpenAI. The checkout failure ran against the real Google Sheet. The others used
the same CSV data loaded locally:

| Scenario | Result |
|---|---|
| checkout failure (real Google Sheet) | Payments backend, INC-101, checks passed on attempt 1 |
| search shows nothing | Catalog and search, INC-094, checks passed |
| wishlist | Accounts and login, "No similar past incident found" |
| prompt forces a wrong team | failed attempt 1, fixed on attempt 2 after the feedback |
| check data has renamed teams | 3 attempts, then Needs Manual Routing |
