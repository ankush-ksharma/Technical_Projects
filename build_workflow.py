"""Builds workflow/incident_router.json from the Python files in code/, the files in prompts/
and the settings in .env.

    python build_workflow.py

The JSON is what you import into n8n. Edit the .js / prompt files, not the JSON.
No secrets end up in the JSON, only the credential ids that setup.sh creates.
"""
import json
from pathlib import Path

HERE = Path(__file__).parent

# fixed ids so re-importing overwrites instead of creating copies
WORKFLOW_ID = "shopnowIncident1"
OPENAI_CRED = {"id": "shopnowOpenAi01", "name": "ShopNow OpenAI"}
GOOGLE_CRED = {"id": "shopnowGoogle01", "name": "ShopNow Google service account"}
CHAT_WEBHOOK_ID = "8d3f6c2a-5b1e-4f7a-9c0d-2e6b4a1f7c35"  # fixed, so the chat URL never changes

CHAT_WELCOME = "\n".join([
    "Hi! Tell me about the incident and I'll say which team should handle it and what to do first.",
    "Send everything in one message, one item per line (Shift+Enter starts a new line):",
    "What happened: ... | Error message: ... (optional) | Customers affected: ... | "
    "Minutes since first report: ...",
])


def read_env():
    env = {}
    path = HERE / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if "=" in line and not line.strip().startswith("#"):
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
    return env


def code(name):
    return (HERE / "code" / name).read_text()


def prompt(name):
    return (HERE / "prompts" / name).read_text().strip()


def node(name, type_, version, position, parameters, **extra):
    return {"parameters": parameters, "id": name.lower().replace(" ", "-"), "name": name,
            "type": type_, "typeVersion": version, "position": position, **extra}


def code_node(name, position, file):
    # Python (Native) runs in the n8n task runner container, see docker-compose.yml
    return node(name, "n8n-nodes-base.code", 2, position, {"language": "pythonNative", "pythonCode": code(file)})


def merge_node(name, position, parameters):
    return node(name, "n8n-nodes-base.merge", 3.2, position, parameters)


def sheet(tab, sheet_url):
    return {
        "authentication": "serviceAccount",
        "documentId": {"__rl": True, "value": sheet_url, "mode": "url"},
        "sheetName": {"__rl": True, "value": tab, "mode": "name"},
    }


def if_node(name, position, left, operator, right=None):
    condition = {"id": name.lower().replace(" ", "-") + "-cond", "leftValue": left, "operator": operator,
                 "rightValue": "" if right is None else right}
    params = {
        "conditions": {
            "options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
            "conditions": [condition],
            "combinator": "and",
        },
        "options": {},
    }
    return node(name, "n8n-nodes-base.if", 2.4, position, params)


def build(env):
    sheet_url = env.get("SHEET_URL", "https://docs.google.com/spreadsheets/d/YOUR_SHEET_ID/edit")
    model = env.get("OPENAI_MODEL", "gpt-5-mini")
    google = {"googleApi": GOOGLE_CRED}

    team_tool_description = (
        "Team Directory. Returns every ShopNow engineering team with: team (exact name), owns (what the team "
        "is responsible for), typical_symptoms_reported, on_call_contact and escalation_channel. Use it to "
        "decide which team owns the problem and how to reach them.")
    history_tool_description = (
        "Incident History. Returns past production incidents with: incident_id, symptoms_reported, "
        "resolving_team, root_cause and resolution. Use it to check whether something like the reported "
        "problem happened before and which team fixed it.")

    nodes = [
        node("Start", "n8n-nodes-base.manualTrigger", 1, [0, 300], {}),
        # second way in: a chat page for the front desk, see docs/WORKFLOW.md
        node("Incident Chat", "@n8n/n8n-nodes-langchain.chatTrigger", 1.4, [-220, 60], {
            "public": True,
            "mode": "hostedChat",
            "authentication": "none",
            "initialMessages": CHAT_WELCOME,
            "options": {
                "title": "ShopNow Incident Router",
                "subtitle": "Which team should handle this incident, and what should I do first?",
                "inputPlaceholder": "What happened: ...",
                "responseMode": "lastNode",
            },
        }, webhookId=CHAT_WEBHOOK_ID),
        code_node("Parse Chat Message", [0, 60], "parse_chat.py"),
        if_node("Details Complete?", [220, 60], "={{ $json.complete }}",
                {"type": "boolean", "operation": "true", "singleValue": True}),
        code_node("Ask For Details", [440, -100], "ask_for_details.py"),
        node("Incident Input", "n8n-nodes-base.set", 3.5, [220, 300], {"assignments": {"assignments": [
            {"id": "f1", "name": "error_summary", "type": "string",
             "value": "Lots of customers are calling to say checkout fails when they try to pay. One customer, "
                      "priya.sharma@gmail.com, says she tried her card 4111 1111 1111 1111 three times."},
            {"id": "f2", "name": "specific_error", "type": "string",
             "value": "Something went wrong. Please try again later."},
            {"id": "f3", "name": "users_affected", "type": "string", "value": "about 300 customers so far"},
            {"id": "f4", "name": "minutes_since_start", "type": "number", "value": 25},
        ]}, "options": {}}),
        code_node("Redact Sensitive Text", [440, 300], "redact.py"),
        code_node("Enrich Context", [660, 300], "enrich.py"),
        node("Load Team Directory", "n8n-nodes-base.googleSheets", 4.7, [880, 440],
             {**sheet("Team Directory", sheet_url), "options": {}},
             credentials=google, executeOnce=True),
        node("Load Incident History", "n8n-nodes-base.googleSheets", 4.7, [880, 600],
             {**sheet("Incident History", sheet_url), "options": {}},
             credentials=google, executeOnce=True),
        # Python code nodes can't read other nodes, so the incident and both tabs are merged into one input
        merge_node("Gather Context", [1100, 300], {"numberInputs": 3}),
        code_node("Agent Input", [1320, 300], "agent_input.py"),
        node("Incident Routing Agent", "@n8n/n8n-nodes-langchain.agent", 3.1, [1560, 300], {
            "promptType": "define",
            "text": "=" + prompt("user_prompt.txt"),
            "hasOutputParser": True,
            "options": {"systemMessage": prompt("system_prompt.md"), "maxIterations": 6},
        }, onError="continueRegularOutput"),
        node("OpenAI Chat Model", "@n8n/n8n-nodes-langchain.lmChatOpenAi", 1.3, [1400, 540], {
            "model": {"__rl": True, "value": model, "mode": "id"},
            "options": {},
        }, credentials={"openAiApi": OPENAI_CRED}),
        node("team_directory", "n8n-nodes-base.googleSheetsTool", 4.7, [1540, 540], {
            "descriptionType": "manual",
            "toolDescription": team_tool_description,
            **sheet("Team Directory", sheet_url),
            "options": {},
        }, credentials=google),
        node("incident_history", "n8n-nodes-base.googleSheetsTool", 4.7, [1680, 540], {
            "descriptionType": "manual",
            "toolDescription": history_tool_description,
            **sheet("Incident History", sheet_url),
            "options": {},
        }, credentials=google),
        node("Routing Output Parser", "@n8n/n8n-nodes-langchain.outputParserStructured", 1.3, [1820, 540], {
            "schemaType": "manual",
            "inputSchema": prompt("output_schema.json"),
        }),
        # the agent only returns its answer, so pair it with the input it was given
        merge_node("Pair Answer", [1840, 300], {"mode": "combine", "combineBy": "combineByPosition",
                                                "options": {}}),
        code_node("Check Agent Output", [2060, 300], "check_output.py"),
        if_node("Checks Passed?", [2280, 300], "={{ $json.passed }}",
                {"type": "boolean", "operation": "true", "singleValue": True}),
        code_node("Validate Decision", [2520, 160], "validate_decision.py"),
        code_node("Final Summary", [2740, 160], "final_summary.py"),
        if_node("Retries Left?", [2520, 460], "={{ $json.attempt }}",
                {"type": "number", "operation": "lt"}, 3),
        code_node("Needs Manual Routing", [2740, 540], "manual_routing.py"),
    ]

    def main(*targets):
        # one output per target; a target can be (node, input index) for multi-input nodes
        outputs = []
        for t in targets:
            name, index = t if isinstance(t, tuple) else (t, 0)
            outputs.append([{"node": name, "type": "main", "index": index}])
        return outputs

    def fan_out(*targets):
        # one output going to several nodes
        return [[{"node": n, "type": "main", "index": i} for n, i in targets]]

    def sub(kind, target="Incident Routing Agent"):
        return {kind: [[{"node": target, "type": kind, "index": 0}]]}

    connections = {
        "Start": {"main": main("Incident Input")},
        "Incident Chat": {"main": main("Parse Chat Message")},
        "Parse Chat Message": {"main": main("Details Complete?")},
        "Details Complete?": {"main": main("Redact Sensitive Text", "Ask For Details")},  # true, false
        "Incident Input": {"main": main("Redact Sensitive Text")},
        "Redact Sensitive Text": {"main": main("Enrich Context")},
        "Enrich Context": {"main": fan_out(("Gather Context", 0), ("Load Team Directory", 0),
                                           ("Load Incident History", 0))},
        "Load Team Directory": {"main": main(("Gather Context", 1))},
        "Load Incident History": {"main": main(("Gather Context", 2))},
        "Gather Context": {"main": main("Agent Input")},
        "Agent Input": {"main": fan_out(("Incident Routing Agent", 0), ("Pair Answer", 0))},
        "Incident Routing Agent": {"main": main(("Pair Answer", 1))},
        "Pair Answer": {"main": main("Check Agent Output")},
        "Check Agent Output": {"main": main("Checks Passed?")},
        "Checks Passed?": {"main": main("Validate Decision", "Retries Left?")},   # true, false
        "Validate Decision": {"main": main("Final Summary")},
        "Retries Left?": {"main": main("Agent Input", "Needs Manual Routing")},  # true = retry
        "OpenAI Chat Model": sub("ai_languageModel"),
        "team_directory": sub("ai_tool"),
        "incident_history": sub("ai_tool"),
        "Routing Output Parser": sub("ai_outputParser"),
    }

    return {
        "id": WORKFLOW_ID,
        "name": "ShopNow Incident Router",
        "nodes": nodes,
        "connections": connections,
        "settings": {"executionOrder": "v1"},
        "pinData": {},
        "active": False,
    }


if __name__ == "__main__":
    out = HERE / "workflow" / "incident_router.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(build(read_env()), indent=2))
    print(f"wrote {out}")
