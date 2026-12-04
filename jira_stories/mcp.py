"""Configuration and read-only tool discovery for Atlassian's MCP server."""

import copy
import os
import sys

import httpx2
from fastmcp.client import Client
from langchain.mcp import MCPAdapter
from langchain_core.tools import BaseTool

MCP_URL = "https://mcp.atlassian.com/v2/mcp"
ALLOWED_TOOLS = {"getAccessibleAtlassianResources", "getJiraIssue"}


def check_config(*, require_openai: bool = True):
    keys = ("JIRA_URL", "JIRA_USERNAME", "JIRA_API_TOKEN")
    if require_openai:
        keys = ("OPENAI_API_KEY", *keys)
    missing = [k for k in keys if not os.getenv(k)]
    if missing:
        sys.exit(f"Set these in your .env file or environment: {missing}")


def _fix_jira_issue_fields_schema(tool: BaseTool) -> BaseTool:
    if tool.name != "getJiraIssue" or not isinstance(tool.args_schema, dict):
        return tool
    schema = copy.deepcopy(tool.args_schema)
    changed = False
    for name in ("fields", "properties"):
        prop = schema.get("properties", {}).get(name, {})
        items = prop.get("items")
        if isinstance(items, dict) and not any(
            key in items for key in ("type", "$ref", "anyOf", "oneOf", "allOf")
        ):
            # Jira field and property names are strings; OpenAI requires an item type.
            items["type"] = "string"
            changed = True
    return tool.model_copy(update={"args_schema": schema}) if changed else tool


async def load_jira_tools(allowed_tools: set[str] | None = None):
    allowed = ALLOWED_TOOLS if allowed_tools is None else allowed_tools
    auth = httpx2.BasicAuth(os.environ["JIRA_USERNAME"], os.environ["JIRA_API_TOKEN"])
    async with MCPAdapter(Client(MCP_URL, auth=auth)) as adapter:
        all_tools = await adapter.list_tools()
    tools = [t for t in all_tools if t.name in allowed]
    missing = allowed - {t.name for t in tools}
    if missing:
        raise RuntimeError(f"Required Atlassian MCP tools unavailable: {sorted(missing)}")
    return [_fix_jira_issue_fields_schema(tool) for tool in tools]
