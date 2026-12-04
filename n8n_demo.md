# Smart Incident Response Agent: demo video script

**Target length:** 8–10 minutes.

Read the text in quotation marks aloud. Actions and expected results are for the presenter. The agent's
wording and tool calls can vary, so describe what the execution actually shows rather than claiming an
expected result that did not occur.

## Before recording

1. Follow [setup](docs/SETUP.md), start n8n, and open **ShopNow Incident Router**. Confirm that the
   Google Sheets and model credentials work and that both tabs contain the data from `sheets/`.
2. Run the checkout and search scenarios below once. Clear or replace pinned test data if it interferes
   with a fresh execution. If a run fails, resolve the issue before recording.
3. Use only fictional incident details. Do not display `.env`, the service-account key, model API keys,
   credential screens, or real customer information. The default card number is a test number.
4. Arrange the n8n canvas so the node names and execution results are readable. Have the Google Sheet open
   in another tab, and the front-desk chat (http://localhost:5678/webhook/8d3f6c2a-5b1e-4f7a-9c0d-2e6b4a1f7c35/chat) in a third tab. Close unrelated tabs and
   notifications.
5. Prepare the **duplicate workflow** for the retry demonstration, as described in section 9.

## 1. Introduction and workflow overview (40 seconds)

**Show:** The complete n8n canvas, moving from left to right. Open **Start** (Manual Trigger) and
**Incident Input** to show the four fields.

**Say:**

> "This is the Smart Incident Response Agent for ShopNow. It helps a front-desk support agent answer two
> questions: which team should handle an incident, and what should we do first?
>
> The workflow starts with a Manual Trigger. The front desk fills in four fields in plain language: what
> was reported, the exact error customers see if there is one, roughly how many customers are affected,
> and how many minutes since the first report. It masks sensitive information,
> estimates severity and urgency, and gives the incident to an AI agent. The agent has tools for the team
> directory and incident history in Google Sheets.
>
> After the agent answers, the workflow checks its response, retries if the checks fail, validates the
> decision, and produces a short summary for the front desk."

## 2. Show the data, system prompt, and agent tools (1 minute)

**Show:** The Google Sheet **ShopNow Support Data** with its **Team Directory** and **Incident History**
tabs. Point to the Payments backend and Catalog and search rows, their contact details, and incidents
INC-101 and INC-094. Mention that the sample data was expanded with two more teams and incidents.

**Say:**

> "The team directory contains each team's responsibilities, typical symptoms, on-call contact, and
> escalation channel. The incident history contains previous symptoms, the team that resolved them, the
> root cause, and the resolution. All of this data is fictional, and I added two more teams and three
> more incidents to the sample data.
>
> The workflow only reads this sheet. It never writes to it, so the sheet does not change when the
> workflow runs."

**Show:** Return to the canvas. Open **Incident Routing Agent** and scroll through the system prompt.
Then open the **team_directory** and **incident_history** tool nodes and show each tool description.

**Say:**

> "The system prompt is the agent's job description. It tells the agent to look up the owning team in the
> team directory, to use incident history when the symptoms may have happened before, to cite the incident
> ID and resolving team when there is a match, to say 'None' when there is no match, and never to invent a
> past incident or contact details. It must give one clear recommendation, not a list of options.
>
> Each tool has its own description, so the agent can tell them apart: one answers 'who owns this and who
> do I contact', the other answers 'has this happened before'. The incident details, including the derived
> severity and urgency, are passed into the prompt.
>
> The workflow also loads both tabs separately so it can check the agent's answer against the sheet."

## 3. Run a checkout incident (1½–2 minutes)

**Show:** Open **Incident Input**. Restore these default values if they were changed:

| Field | Value |
|---|---|
| `error_summary` | `Lots of customers are calling to say checkout fails when they try to pay. One customer, priya.sharma@gmail.com, says she tried her card 4111 1111 1111 1111 three times.` |
| `specific_error` | `Something went wrong. Please try again later.` |
| `users_affected` | `about 300 customers so far` |
| `minutes_since_start` | `25` |

**Say:**

> "First, customers report that checkout fails at the payment step. About 300 customers are affected,
> and the first report was 25 minutes ago. The example contains a fictional email and a test card number
> to demonstrate the privacy guardrail."

**Do:** Execute the workflow. Open the output of **Redact Sensitive Text**.

**Say:**

> "Before the incident reaches the agent, the email is replaced with EMAIL and the card number with CARD
> NUMBER. The same step is designed to mask phone numbers and long token-like strings."

**Show:** The `[EMAIL]` and `[CARD NUMBER]` placeholders, then the output of **Enrich Context**.

**Say:**

> "The enriched result is high severity and ongoing urgency. The severity starts with the estimated
> number affected: fewer than 10 is low, 10 to 99 is medium, and 100 or more is high. A payment-related
> report raises severity by one level, up to high. For urgency, under 15 minutes is new, 15 to 60 is
> ongoing, and over 60 is prolonged."

**Show:** Open **Incident Routing Agent** execution details and its tool-call logs. If present, show
the `team_directory` and `incident_history` calls. Then open **Check Agent Output** and **Final Summary**.

**Say, if shown by the execution:**

> "The agent looked up the team and checked for similar incidents. The recommended team is Payments
> backend, with its contact and channel from the directory. INC-101 is a similar checkout incident
> resolved by that team. The first action is to contact the on-call team; the previous resolution gives
> them useful context, not a command for the front desk to make an engineering change.
>
> The final output is a readable summary: who to contact, what to do first, the history, and a message
> for customers."

**Presenter check:** Look for `payments-oncall@shopnow.example`, `#payments-oncall`, INC-101, and the
actual first action. Show the check result and any validation notes. If the model selects a different
incident or team, or skips a tool, do not claim the expected result was demonstrated.

## 4. Change the incident: search (1 minute)

**Do:** In **Incident Input**, replace all four fields:

| Field | Value |
|---|---|
| `error_summary` | `Customers say the search bar shows nothing, even for "shoes"` |
| `specific_error` | *(empty)* |
| `users_affected` | `a handful` |
| `minutes_since_start` | `5` |

Execute the workflow and show **Enrich Context**, the agent's tool-call logs, and **Final Summary**.

**Say:**

> "Now the problem is empty search results, affecting a handful of customers for five minutes. The
> workflow estimates five customers, so this is low severity and new urgency.
>
> For this scenario we expect Catalog and search, rather than Payments backend. A matching historical
> incident is INC-094, which was resolved by Catalog and search. For a low-severity case the first
> action should log the problem with the team without paging the on-call person."

**Presenter check:** Confirm the actual summary and tool logs support the narration. The directory
contact is `catalog-oncall@shopnow.example` and the channel is `#catalog-search`. If the result differs,
show and explain the actual result rather than presenting the expected one as a fact.

## 5. Mask a phone number and access key (1 minute)

**Do:** Replace all four fields and execute:

| Field | Value |
|---|---|
| `error_summary` | `Nobody can log in, the OTP code never arrives. A customer called from +91 98765 43210 and pasted her access key demo_key_7Fq2Lm9XzR4tB8wK1pN6` |
| `specific_error` | *(empty)* |
| `users_affected` | `everyone trying to log in` |
| `minutes_since_start` | `95` |

**Show:** **Redact Sensitive Text**, **Enrich Context**, the agent's tool-call logs, and **Final Summary**.

**Say:**

> "This report contains a phone number and an access key. Both are masked as PHONE and SECRET before the
> agent sees them. Short numbers, such as an error code or 95 minutes, are not masked.
>
> The problem has been going on for over an hour, so urgency is prolonged. We expect Accounts and login,
> with INC-110 as the similar past incident."

**Presenter check:** Confirm `[PHONE]` and `[SECRET]` appear in the redacted text. Describe the
severity, team, and incident that the execution actually shows. The directory contact is
`accounts-oncall@shopnow.example` and the channel is `#accounts-oncall`.

## 6. Show a report without a matching incident (40 seconds)

**Do:** Replace all four fields and execute:

| Field | Value |
|---|---|
| `error_summary` | `Customers can't save items to their wishlist; the heart button does nothing` |
| `specific_error` | *(empty)* |
| `users_affected` | `some` |
| `minutes_since_start` | `10` |

**Show:** The agent's execution details and **Final Summary**.

**Say:**

> "This report does not clearly match any incident in our sample history. The agent should use None
> instead of inventing an incident, and the summary should say that no similar past incident was found.
> When the symptoms clearly do not match past incidents, the agent does not need to call the history tool.
> A person should review the team choice if the directory does not clearly identify an owner."

**Presenter check:** Confirm the actual output says no similar past incident was found. Show the agent
logs to establish whether it called or skipped the history **tool**; do not assume either. The separate
**Load Incident History** node still reads the sheet for validation even if the agent skips its tool.

## 7. Use the front-desk chat (1 minute)

**Show:** The chat page in the browser. Point to the welcome message and the format it asks for.

**Say:**

> "Front-desk agents shouldn't have to open the workflow editor. The same workflow also has a Chat
> Trigger, so they can use this chat page instead. They send the report in one message, and the chat
> replies with the same summary."

**Do:** Type this message, using **Shift+Enter** between lines, and press **Enter** to send:

```text
What happened: A few people say they were charged twice for the same order
Error message: none
Customers affected: 3
Minutes since first report: 40
```

**Say, while it runs and when the answer appears:**

> "The chat goes through exactly the same steps: masking, severity and urgency, the agent with its two
> sheet tools, the checks, and validation. Only three customers are affected, but money is involved, so
> severity goes up from low to medium. Forty minutes means ongoing. We expect Payments backend, with
> INC-087 as the similar past incident."

**Do:** Send just `Checkout is broken`.

**Say:**

> "If the message is missing how many customers are affected or how long it has been going on, the chat
> asks for the missing details instead of guessing, and nothing is sent to the AI agent."

**Presenter check:** Describe the team, incident and severity that the chat actually shows. Optionally
open the run in the editor's **Executions** tab to show it used the same nodes. More messages to try are
in [Chat messages to paste](#chat-messages-to-paste).

## 8. Explain checks, retries, and validation (45 seconds)

**Show:** **Check Agent Output**, **Checks Passed?**, **Retries Left?**, **Validate Decision**, and
**Needs Manual Routing** on the canvas. Show a successful check and validation from a completed run.

**Say:**

> "The output guardrail checks that the team name exactly matches the directory, the contact and channel
> match that team, the incident ID is either None or exists in the history, and a high-severity incident
> is not dismissed with just monitoring.
>
> If a check fails, the reason goes back to the agent. There is one initial attempt and at most two
> retries. If all three fail, the workflow asks a support lead to route the incident manually.
>
> After the output checks pass, a separate rule-based step checks whether the action fits the severity
> and whether the stated tone fits the urgency. Any concerns appear as 'Please double-check' in the
> summary; those decision-validation notes do not themselves trigger a retry."

## 9. Demonstrate bounded retries (1 minute)

**Preparation, off camera:** Duplicate the workflow in n8n and label the copy as a retry demonstration.
In the copy's **Check Agent Output** Python code, immediately before the final `return`, add:

```python
problems.append("DEMO ONLY: simulated output check failure.")
```

Save and test the copy. This deliberately fails the guardrail on every attempt; it does not demonstrate
that the agent actually produced an invalid answer. Do not make this change to the original workflow.

**Show:** Execute the duplicate. Open **Check Agent Output** and use the run selector to show attempts
1, 2, and 3. Show the feedback in **Agent Input** on a retry and the final **Needs Manual Routing** output.

**Say:**

> "In this separate demo copy, I've deliberately simulated a failed output check. You can see the failure
> reason being fed back to the agent. After the initial attempt and two retries, the workflow stops and
> asks a support lead to route the incident manually. This is a simulated failure, not a claim that the
> agent gave a bad answer in this run."

**Presenter check:** If the loop or manual-routing result does not appear, do not claim it worked; show
the intended path on the original canvas instead. Leave the original workflow unchanged.

## 10. Close and show the deliverable (20 seconds)

**Show:** Return to the original workflow and show its export/download option or the existing
`workflow/incident_router.json` file. Do not open credential files.

**Say:**

> "To summarize, this workflow protects sensitive text, enriches the incident, uses sheet-backed team and
> history tools, checks the recommendation, and gives the front desk a clear next step. The workflow JSON
> export is included with the submission."

The workflow recommends actions; this demo does not send an actual page, email, or customer message.

## Chat messages to paste

Send each report as **one message**, one item per line. Press **Shift+Enter** for a new line and
**Enter** to send. "Error message" is optional and can be `none`. The time can be minutes or hours, for
example `25` or `1.5 hours`. Each message is a separate run, so always send all four lines together. A
full answer takes about 30–40 seconds.

The expected results are what the scenario is designed to show. The agent's answer can differ, so
describe what the chat actually shows.

**Checkout failure.** Expected: Payments backend, INC-101, high severity, ongoing; email and card masked.

```text
What happened: Lots of customers are calling to say checkout fails when they try to pay. One customer, priya.sharma@gmail.com, says she tried her card 4111 1111 1111 1111 three times.
Error message: Something went wrong. Please try again later.
Customers affected: about 300 customers so far
Minutes since first report: 25
```

**Search not working.** Expected: Catalog and search, INC-094, low severity, new; no need to page anyone.

```text
What happened: Customers say the search bar shows nothing, even for "shoes"
Error message: none
Customers affected: a handful
Minutes since first report: 5
```

**Charged twice.** Expected: Payments backend, INC-087, medium severity (raised because money is
involved), ongoing.

```text
What happened: A few people say they were charged twice for the same order
Error message: none
Customers affected: 3
Minutes since first report: 40
```

**Login problem with a phone number and access key.** Expected: Accounts and login, INC-110, prolonged
urgency; phone number and key masked.

```text
What happened: Nobody can log in, the OTP code never arrives. A customer called from +91 98765 43210 and pasted her access key demo_key_7Fq2Lm9XzR4tB8wK1pN6
Error message: none
Customers affected: everyone trying to log in
Minutes since first report: 95
```

**No matching past incident.** Expected: "No similar past incident found"; no invented incident.

```text
What happened: Customers can't save items to their wishlist; the heart button does nothing
Error message: none
Customers affected: some
Minutes since first report: 10
```

**Missing details.** Send just `Checkout is broken`. Expected: the chat asks for the customers affected
and the minutes since the first report, without calling the AI agent.

## Coverage checklist

Before finishing the recording, confirm that each item was shown:

| Assignment item | Section |
|---|---|
| Manual Trigger and four plain-language inputs | 1, 3 |
| Front-desk chat UI using the same workflow | 7 |
| Redaction of email, card number, phone number, and token | 3, 5 |
| `severity_hint` and `urgency` with thresholds explained | 3, 4, 5 |
| Google Sheet with Team Directory and Incident History tabs | 2 |
| System prompt and two described Google Sheets tools | 2 |
| History match cited with incident ID and resolving team | 3, 4, 5 |
| No match reported clearly, without an invented incident | 6 |
| Different input produces a different team | 3, 4, 5 |
| Team and contact details come from the sheet | 3, 4, 5, 7, 8 |
| Output checks: exact team, real incident ID, high severity not downplayed | 8 |
| Failure reason sent back, at most two retries, then manual routing | 9 |
| Decision validation: action fits severity, tone fits urgency | 8 |
| Plain-text final summary, not raw JSON | 3, 7 |
| Workflow JSON export | 10 |
