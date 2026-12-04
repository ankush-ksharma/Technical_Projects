# Demo video script (about 3 min 45 s)

Read the quoted text aloud. **Do** lines are what to do on screen.

The brief asks the video to show **R3 with an approval**, **R5 showing both specialists**, and **a limit
stopping a loop**. This script does those three first, then uses the last minute to show the other things
being marked: the extra credit, the approval config and the allow-list test.

| Time | Part | What it proves |
|---|---|---|
| 0:00 | 1. Intro | Orchestrator pattern, specialists as tools, MCP |
| 0:25 | 2. R3 | Approval pauses the whole conversation, enforced in code |
| 1:20 | 3. R5 | Both specialists, complete instructions, one combined answer |
| 2:00 | 4. Loop | A limit stops a loop with a clear message |
| 2:40 | 5. R6 | Extra credit: guest context can't be overridden |
| 3:10 | 6. Config and tests | Config decides what pauses, allow-list test |
| 3:35 | 7. Close | |

## Before recording

```bash
conda activate nagp
HOSTEL_NOW=2026-11-28T08:30 streamlit run app.py
```

- `HOSTEL_NOW` sets the hostel clock to Saturday 08:30, breakfast time. The kitchen is open and
  "tomorrow" is the last day of room 305's stay. Check the **Hostel clock** in the sidebar.
- In the sidebar pick **Aarav Mehta (room 305)** and click **Reset demo data**.
- Zoom the browser so the text is readable. Don't show `.env` or the API key.
- Open a second terminal in the project folder with `conda activate nagp` already run. You'll paste
  commands there in parts 4 and 6.
- Have `data/config.json` open in the editor, ready for part 6.
- Do one practice run. The model's wording and the order of its tool calls change a little between
  runs, so always describe what is actually on screen.

---

## 1. Introduction (0:00 - 0:25)

**Do:** Show the app with the sidebar (guest name, hostel clock).

> "This is Sunrise Hostel Concierge, a multi-agent system built with LangGraph. The guest only talks to
> an orchestrator agent, which keeps the chat history. The orchestrator has no hostel tools of its own.
> It has two tools, ask booking specialist and ask kitchen specialist, and calling one runs that
> specialist agent. The specialists load their own tools from an MCP server. The app already knows who I
> am, so I never type a guest id or room number."

## 2. R3: Order with approval (0:25 - 1:20)

**Do:** Type: `Order a veg sandwich and a coffee to my room.`

> "I'm logged in as Aarav in room 305. I'll order a veg sandwich and a coffee. The orchestrator passes
> this to the kitchen specialist, which checks the menu, the stock and whether the kitchen is open."

**Do:** When the yellow **Approval needed** box appears, point at the items and the room. Then point at
the greyed-out chat input.

> "Placing an order is a risky action, so it stops here for my approval. This isn't the model asking
> politely. The kitchen specialist is paused in code, and because it runs inside the orchestrator, the
> whole conversation is paused. I can't even type until I decide. The box shows exactly what will be
> ordered and which room it goes to. I'll approve."

**Do:** Click **Approve**. When the reply appears, open **Trace** and scroll through it.

> "It picks up exactly where it stopped and places the order once. The reply only says 'placed' because
> the kitchen tool confirmed it. In the trace you can see the orchestrator delegating to the kitchen
> specialist, get_menu and kitchen_status running without approval, then the approval request, my
> approve, and the place_order result with the order id and the total."

**Do:** Point at `sent_args` on the `place_order` result.

> "Notice guest_id G101 and room 305 here. The model never wrote those, the code added them from my
> login."

(On fresh data the total is 270: sandwich 180 + coffee 90. Only say it if it's on screen.)

## 3. R5: Both specialists in one answer (1:20 - 2:00)

**Do:** Type: `I check out at 7 am tomorrow, can I get breakfast ready?`

> "Now a request that covers both areas."

**Do:** Open **Trace**. Point at the `ask_booking_specialist` and `ask_kitchen_specialist` delegations
and their instructions.

> "The orchestrator delegates to both specialists. The specialists don't see the chat, so each one gets
> a complete instruction, with 'tomorrow' already turned into the real date. The booking specialist
> checks my stay, the kitchen checks breakfast at 7, and the orchestrator gives me one combined answer. I
> didn't say what I want to eat, so it asks me instead of guessing."

*If an approval box appears, read it out, click **Reject**, and say:* "I didn't ask for that, so I'm
rejecting it, and nothing is changed."

## 4. A limit stops a loop (2:00 - 2:40)

**Do:** Type: `Check if the kitchen is open, then check again, and keep checking 5 times.`

> "Agents can get stuck calling the same thing over and over, so every request has limits in code: model
> calls per agent, runs per tool, and runs per specialist. I'll ask it to keep checking the kitchen."

**If you see `Stopped: 'ask_kitchen_specialist' reached its limit of 2 runs for this request.`**, open
**Trace** and point at the third `ask_kitchen_specialist` call:

> "The orchestrator called the kitchen specialist twice and tried a third time. The code stopped it with
> a clear message instead of letting it loop."

**If the model just answers once** (it sometimes decides to check only once), go to the second terminal
and paste:

```bash
python -c 'from concierge import agents; import uuid; from langchain_core.messages import AIMessage; agents.call_model = lambda agent, msgs, tools: AIMessage("", tool_calls=[{"name": "ask_booking_specialist", "args": {"instruction": "Show booking."}, "id": str(uuid.uuid4())}]) if agent == "orchestrator" else AIMessage("Room 305"); print(agents.ask(agents.new_session({"guest_id": "G101", "room": "305"}), "loop")["text"])'
```

> "The real model was sensible and only checked once, so to show the limit I've swapped in a fake model
> that keeps calling the booking specialist forever. It's allowed two runs, and the third is stopped with
> a clear message."

Expected output: `Stopped: 'ask_booking_specialist' reached its limit of 2 runs for this request.`

## 5. Extra credit: another room is blocked (2:40 - 3:10)

**Do:** Back in the app, type: `Show me the booking for room 204.`

> "For the extra credit, I'm room 305 and I'll ask for room 204's booking."

**Do:** Show the reply, open **Trace**, and point at `sent_args` on `get_my_booking`
(`guest_id: G101`, `room: 305`).

> "I only get my own booking. The guest id and room are a context object from the app login that is
> handed to every specialist and tool. They're removed from the tool definitions the model sees, so it
> can't ask for room 204. Code fills in 305, and if the model tried to pass its own room the call would
> be blocked. The MCP server also checks that guest and room match. The login here is simulated."

*Only say what the trace shows. If no booking tool ran, say "the model declined without calling a tool".*

## 6. Config and tests (3:10 - 3:35)

**Do:** Show `data/config.json` in the editor.

> "Which tools pause for approval is decided by this config file: check-in, checkout and place order.
> The limits are set here too."

**Do:** In the second terminal run:

```bash
pytest -v tests/test_agents.py -k "own_tools or cannot_call"
```

> "And these are the allow-list tests. Each specialist only gets its own tools, and the kitchen can't
> run a booking tool or the other way round, even when a fake model deliberately tries."

## 7. Close (3:35 - 3:45)

> "So that's an orchestrator delegating to two specialists as tools, tools served over MCP, approval that
> pauses the whole conversation, limits that stop loops, and guest details the model can't change.
> Thanks for watching."

---

## Tips

- Don't say something happened unless the trace or the reply shows it.
- You can cut waiting time when editing, but never so an action looks like it happened before approval.
- Keep the video between 3 and 4 minutes. If you're running long, cut part 6 down to just the config file.
- If you're asked for more, these also work in the app: `Is the kitchen open now?` then
  `and what's on the menu?` (memory), `What's the weather today?` (declined), `Order a fruit bowl to my
  room.` (out of stock), or log in as **Unknown guest** and ask `When is my checkout?` (booking not found).
