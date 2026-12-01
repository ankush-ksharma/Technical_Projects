"""Prints the n8n credentials (OpenAI + Google service account) as JSON, built from .env.

Used by setup.sh, which pipes it straight into `n8n import:credentials`,
so the secrets are never written to a file in this folder.
"""
import json
import sys
from pathlib import Path

from build_workflow import GOOGLE_CRED, HERE, OPENAI_CRED, read_env

env = read_env()
missing = [k for k in ("OPENAI_API_KEY", "GOOGLE_SERVICE_ACCOUNT_FILE") if not env.get(k)]
if missing:
    sys.exit(f"Missing in .env: {', '.join(missing)}")

key_file = Path(env["GOOGLE_SERVICE_ACCOUNT_FILE"])
if not key_file.is_absolute():
    key_file = HERE / key_file
service_account = json.loads(key_file.read_text())

credentials = [
    {**OPENAI_CRED, "type": "openAiApi", "data": {"apiKey": env["OPENAI_API_KEY"]}},
    {**GOOGLE_CRED, "type": "googleApi", "data": {
        "region": "global",
        "email": service_account["client_email"],
        "privateKey": service_account["private_key"],
    }},
]
print(json.dumps(credentials))
