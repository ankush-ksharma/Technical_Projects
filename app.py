import json
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from concierge.orchestrator import Concierge, describe  # noqa: E402
from mcp_server import store  # noqa: E402

TRACE_DIR = Path(__file__).parent / "traces"

st.set_page_config(page_title="Sunrise Hostel Concierge")
st.title("Sunrise Hostel Concierge")

# Pretend login. In a real app this comes from the session, the guest never types it.
guests = json.loads((store.SEED_DIR / "guests.json").read_text())
logins = {f"{g['name']} (room {g['room']})": {"guest_id": g["id"], "room": g["room"]} for g in guests}
logins["Unknown guest (no booking)"] = {"guest_id": "G999", "room": "000"}

with st.sidebar:
    who = st.selectbox("Logged in as", list(logins))
    tight = st.checkbox("Tight limits (demo)")
    if st.button("Reset demo data"):
        store.reset()
        st.session_state.clear()
        st.rerun()
    st.caption(f"Hostel clock: {store.now():%a %Y-%m-%d %H:%M}")

if st.session_state.get("login") != (who, tight):
    st.session_state.login = (who, tight)
    st.session_state.bot = Concierge(logins[who], limits_file="limits_demo.yaml" if tight else "limits.yaml")
    st.session_state.chat = []
    st.session_state.trace_file = TRACE_DIR / f"session-{datetime.now():%Y%m%d-%H%M%S}.jsonl"

bot = st.session_state.bot
chat = st.session_state.chat


def handle(reply):
    if reply.approval:
        return  # paused, the approval box is shown on the next run
    chat.append({"role": "assistant", "text": reply.text, "trace": reply.trace})
    TRACE_DIR.mkdir(exist_ok=True)
    with open(st.session_state.trace_file, "a") as f:
        line = {"guest": bot.ctx, "user": bot.user_text, "answer": reply.text, "trace": reply.trace}
        f.write(json.dumps(line) + "\n")


for msg in chat:
    with st.chat_message(msg["role"]):
        st.markdown(msg["text"])
        if msg.get("trace"):
            with st.expander("Trace"):
                st.json(msg["trace"])

if bot.pending:
    with st.chat_message("assistant"):
        st.warning(f"Approval needed ({bot.pending['agent']} specialist): {describe(bot.pending, bot.ctx)}")
        approve, reject = st.columns(2)
        if approve.button("Approve", use_container_width=True):
            chat.append({"role": "user", "text": "Approved"})
            with st.spinner("Working..."):
                handle(bot.decide(True))
            st.rerun()
        if reject.button("Reject", use_container_width=True):
            chat.append({"role": "user", "text": "Rejected"})
            with st.spinner("Working..."):
                handle(bot.decide(False))
            st.rerun()

prompt = st.chat_input("Ask about your stay or order food", disabled=bot.pending is not None)
if prompt:
    chat.append({"role": "user", "text": prompt})
    with st.spinner("Thinking..."):
        handle(bot.ask(prompt))
    st.rerun()
