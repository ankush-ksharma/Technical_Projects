"""Configuration and read-only tool discovery for Atlassian's MCP server."""

import os
import sys

import httpx2
from fastmcp.client import Client
from langchain.mcp import MCPAdapter

MCP_URL = "https://mcp.atlassian.com/v2/mcp"
ALLOWED_TOOLS = {"getAccessibleAtlassianResources", "getJiraIssue"}


def check_config():
    missing = [
        k for k in ("OPENAI_API_KEY", "JIRA_URL", "JIRA_USERNAME", "JIRA_API_TOKEN")
        if not os.getenv(k)
    ]
    if missing:
        sys.exit(f"Set these in your .env file or environment: {missing}")


async def load_jira_tools():
    auth = httpx2.BasicAuth(os.environ["JIRA_USERNAME"], os.environ["JIRA_API_TOKEN"])
    async with MCPAdapter(Client(MCP_URL, auth=auth)) as adapter:
        all_tools = await adapter.list_tools()
    tools = [t for t in all_tools if t.name in ALLOWED_TOOLS]
    missing = ALLOWED_TOOLS - {t.name for t in tools}
    if missing:
        raise RuntimeError(f"Required Atlassian MCP tools unavailable: {sorted(missing)}")
    return tools
