"""Configuration and read-only tool discovery for the Jira MCP server."""

import os
import shutil
import sys

from fastmcp.client import Client
from langchain.mcp import MCPAdapter

ALLOWED_TOOLS = {"jira_get_issue", "jira_search"}
JIRA_ENV_KEYS = [
    "JIRA_URL", "JIRA_USERNAME", "JIRA_API_TOKEN", "JIRA_PERSONAL_TOKEN",
    "JIRA_SSL_VERIFY", "JIRA_PROJECTS_FILTER",
]


def check_config():
    missing = [k for k in ("OPENAI_API_KEY", "JIRA_URL") if not os.getenv(k)]
    if not (os.getenv("JIRA_API_TOKEN") or os.getenv("JIRA_PERSONAL_TOKEN")):
        missing.append("JIRA_API_TOKEN (or JIRA_PERSONAL_TOKEN)")
    if os.getenv("JIRA_API_TOKEN") and not os.getenv("JIRA_USERNAME") and not os.getenv("JIRA_PERSONAL_TOKEN"):
        missing.append("JIRA_USERNAME (your Atlassian email, needed together with JIRA_API_TOKEN)")
    if missing:
        sys.exit(f"Set these in your .env file or environment: {missing}")
    if not shutil.which("uvx"):
        sys.exit("uvx not found. Install uv: https://docs.astral.sh/uv/")


def mcp_config():
    return {
        "mcpServers": {
            "jira": {
                "command": "uvx",
                "args": ["mcp-atlassian"],
                "env": {
                    **{k: os.environ[k] for k in JIRA_ENV_KEYS if os.getenv(k)},
                    "PATH": os.environ["PATH"],
                    "HOME": os.environ.get("HOME", ""),
                },
            }
        }
    }


async def load_jira_tools():
    # The server uses the legacy MCP handshake; the returned tools retain the client.
    async with MCPAdapter(Client(mcp_config(), mode="legacy")) as adapter:
        all_tools = await adapter.list_tools()
    tools = [t for t in all_tools if t.name in ALLOWED_TOOLS]
    if not tools:
        raise RuntimeError(f"None of {sorted(ALLOWED_TOOLS)} found. Server tools: {sorted(t.name for t in all_tools)}")
    return tools
