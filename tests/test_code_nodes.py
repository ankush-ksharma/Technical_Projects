"""Runs the Code node scripts outside n8n, the way n8n does: as a function body with _items."""
import csv
import textwrap
from pathlib import Path

HERE = Path(__file__).parent.parent


def run(node_file, *items):
    body = textwrap.indent((HERE / "code" / node_file).read_text(), "    ")
    scope = {}
    exec(f"def node(_items):\n{body}", scope)
    return scope["node"]([{"json": i} for i in items])[0]["json"]


def rows(name):
    return list(csv.DictReader(open(HERE / "sheets" / name)))


INCIDENT = {
    "error_summary": "Customer priya.sharma@gmail.com called from +91 98765 43210, card 4111 1111 1111 1111 "
                     "failed, error 502 for 500 users",
    "specific_error": "key sk_live_51HxYzAbC123dEf456GhI789 leaked",
    "users_affected": "about 300",
    "minutes_since_start": 25,
}


def prepared():
    incident = run("enrich.py", run("redact.py", INCIDENT))
    return run("agent_input.py", incident, *rows("team_directory.csv"), *rows("incident_history.csv"))


GOOD = {
    "primary_team": "Payments backend", "reason": "payment step", "matched_incident_id": "INC-101",
    "first_action": "Post in #payments-oncall now and email payments-oncall@shopnow.example.",
    "on_call_contact": "payments-oncall@shopnow.example", "escalation_channel": "#payments-oncall",
    "customer_message": "Sorry, we are on it.", "tone": "apologetic",
}


def test_redaction():
    r = run("redact.py", INCIDENT)
    assert r["error_summary"] == ("Customer [EMAIL] called from [PHONE], card [CARD NUMBER] failed, "
                                  "error 502 for 500 users")
    assert r["specific_error"] == "key [SECRET] leaked"
    assert set(r["redacted"]) == {"email", "phone", "card number", "token"}


def test_enrichment_thresholds():
    def enrich(users, minutes, summary="search is broken"):
        r = run("enrich.py", {"error_summary": summary, "specific_error": "",
                              "users_affected": users, "minutes_since_start": minutes})
        return r["severity_hint"], r["urgency"]

    assert enrich("a handful", 5) == ("low", "new")
    assert enrich("dozens", 30) == ("medium", "ongoing")
    assert enrich("about 300", 90) == ("high", "prolonged")
    assert enrich("one customer", 10, "charged twice") == ("medium", "new")  # money bump


def test_agent_input_first_attempt_and_retry():
    data = prepared()
    assert data["attempt"] == 1 and data["feedback"] == ""
    assert "Payments backend" in data["team_names"] and "INC-101" in data["incident_ids"]

    failed = run("check_output.py", {**data, "output": {**GOOD, "primary_team": "Payments"}})
    retry = run("agent_input.py", failed)
    assert retry["attempt"] == 2 and "not an exact team name" in retry["feedback"]


def test_checks_pass_for_good_answer():
    r = run("check_output.py", {**prepared(), "output": GOOD})
    assert r["passed"] and r["problems"] == []


def test_checks_catch_bad_answer():
    bad = {**GOOD, "primary_team": "Payments", "matched_incident_id": "INC-999",
           "first_action": "Just monitor for now"}
    r = run("check_output.py", {**prepared(), "output": bad})
    assert not r["passed"] and len(r["problems"]) == 3


def test_checks_catch_missing_output():
    r = run("check_output.py", {**prepared(), "error": "parser failed"})
    assert r["problems"] == ["Your answer was not in the required JSON format."]


def test_validation_ignores_negated_paging():
    def notes(action):
        d = {**prepared(), "severity_hint": "low", "urgency": "new",
             "agent_output": {**GOOD, "first_action": action, "tone": "calm"}}
        return run("validate_decision.py", d)["validation"]["notes"]

    assert notes("Post in #payments-oncall (do not page on-call).") == []
    assert notes("Click the heart on the product page and post in #payments-oncall") == []
    assert notes("Page the on-call team immediately") != []


def test_final_summary_and_manual_routing():
    checked = run("check_output.py", {**prepared(), "output": GOOD})
    summary = run("final_summary.py", run("validate_decision.py", checked))["summary"]
    assert summary.startswith("SEND TO: Payments backend")
    assert "INC-101" in summary and "masked" in summary

    failed = run("check_output.py", {**prepared(), "attempt": 3, "output": {**GOOD, "primary_team": "X"}})
    assert run("manual_routing.py", failed)["summary"].startswith("NEEDS MANUAL ROUTING")


def test_parse_chat_message():
    r = run("parse_chat.py", {"chatInput": "What happened: Customers say checkout fails: card declined\n"
                                            "Error message: none\nCustomers affected: about 300\n"
                                            "Minutes since first report: 1.5 hours"})
    assert r["error_summary"] == "Customers say checkout fails: card declined"
    assert r["specific_error"] == "" and r["users_affected"] == "about 300"
    assert r["minutes_since_start"] == 90 and r["complete"]

    # an unlabeled sentence with a colon stays in the summary instead of becoming another field
    r = run("parse_chat.py", {"chatInput": "Customers say search is empty: even for shoes"})
    assert r["error_summary"] == "Customers say search is empty: even for shoes"
    assert not r["complete"] and r["missing"] == ["Customers affected", "Minutes since first report"]
    assert "Missing: Customers affected, Minutes since first report" in run("ask_for_details.py", r)["output"]
