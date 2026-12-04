"""Streamlit chat app.   streamlit run app.py"""
import json
from datetime import datetime
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

load_dotenv()

from concierge import agents, mcp_server  # noqa: E402

TRACE_DIR = Path(__file__).parent / "traces"

st.set_page_config(page_title="Sunrise Hostel Concierge")
st.title("Sunrise Hostel Concierge")

# Pretend login. In a real app this comes from the login session, the guest never types it.
guests = json.loads((mcp_server.DATA_DIR / "guests.json").read_text())
logins = {f"{g['name']} (room {g['room']})": {"guest_id": g["id"], "room": g["room"]} for g in guests}
logins["Unknown guest (no booking)"] = {"guest_id": "G999", "room": "000"}

with st.sidebar:
    who = st.selectbox("Logged in as", list(logins))
    if st.button("Reset demo data"):
        mcp_server.reset_data()
        st.session_state.clear()
        st.rerun()
    st.caption(f"Hostel clock: {mcp_server.now():%a %Y-%m-%d %H:%M}")

# a new login starts a new chat
if st.session_state.get("login") != who:
    st.session_state.login = who
    st.session_state.session = agents.new_session(logins[who])
    st.session_state.chat = []
    st.session_state.trace_file = TRACE_DIR / f"session-{datetime.now():%Y%m%d-%H%M%S}.jsonl"

session = st.session_state.session
chat = st.session_state.chat


def show_reply(reply):
    if reply["approval"]:
        return  # paused, the approval box is shown on the next run
    chat.append({"role": "assistant", "text": reply["text"], "trace": reply["trace"]})
    TRACE_DIR.mkdir(exist_ok=True)
    with open(st.session_state.trace_file, "a") as f:
        line = {"guest": session["guest"], "user": session["question"], "answer": reply["text"], "trace": reply["trace"]}
        f.write(json.dumps(line) + "\n")


for msg in chat:
    with st.chat_message(msg["role"]):
        st.markdown(msg["text"])
        if msg.get("trace"):
            with st.expander("Trace"):
                st.json(msg["trace"])

def send(text, spinner_text, get_reply):
    # show the guest's message straight away, then wait for the answer under it
    chat.append({"role": "user", "text": text})
    with st.chat_message("user"):
        st.markdown(text)
    with st.chat_message("assistant"):
        with st.spinner(spinner_text):
            show_reply(get_reply())
    st.rerun()


pending = session["pending"]
decision = None
if pending:
    with st.chat_message("assistant"):
        st.warning(f"Approval needed ({pending['agent']} specialist): "
                   f"{agents.describe_approval(pending, session['guest'])}")
        approve, reject = st.columns(2)
        if approve.button("Approve", use_container_width=True):
            decision = True
        if reject.button("Reject", use_container_width=True):
            decision = False

if decision is not None:
    send("Approved" if decision else "Rejected", "Working...", lambda: agents.decide(session, decision))

prompt = st.chat_input("Ask about your stay or order food", disabled=pending is not None)
if prompt:
    send(prompt, "Thinking...", lambda: agents.ask(session, prompt))
