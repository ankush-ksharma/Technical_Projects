"""LangGraph workflow to list every visible story in a Jira project."""

import json
import os
import re
import uuid
from typing import Any, TypedDict

from langchain_core.messages import ToolMessage
from langgraph.graph import END, START, StateGraph

from jira_stories.mcp import load_jira_tools

PROJECT_KEY = re.compile(r"^[A-Z][A-Z0-9_]*$")
LIST_TOOLS = {"getAccessibleAtlassianResources", "searchJiraIssuesUsingJql"}


class StorySummary(TypedDict):
    key: str
    title: str


class ListState(TypedDict):
    project: str
    cloud_id: str
    stories: list[StorySummary]


async def _call_tool(tool: Any, args: dict) -> Any:
    message = await tool.ainvoke({
        "type": "tool_call", "name": tool.name, "id": str(uuid.uuid4()), "args": args,
    })
    if not isinstance(message, ToolMessage):
        raise RuntimeError(f"{tool.name} returned an unexpected response")
    if message.status == "error":
        raise RuntimeError(f"{tool.name} failed: {message.text}")
    if isinstance(message.artifact, dict) and message.artifact.get("structured_content") is not None:
        return message.artifact["structured_content"]
    content = message.content
    if isinstance(content, list):
        texts = [block["text"] for block in content if isinstance(block, dict) and block.get("type") == "text"]
        if len(texts) != 1:
            raise RuntimeError(f"{tool.name} returned an unexpected content format")
        content = texts[0]
    if not isinstance(content, str):
        raise RuntimeError(f"{tool.name} returned an unexpected content format")
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{tool.name} returned invalid JSON") from exc


async def build_list_agent():
    tools = {tool.name: tool for tool in await load_jira_tools(LIST_TOOLS)}
    site_url = os.environ["JIRA_URL"].rstrip("/")

    async def resolve_site(state: ListState):
        resources = await _call_tool(tools["getAccessibleAtlassianResources"], {})
        if isinstance(resources, dict):
            resources = resources.get("resources")
        if not isinstance(resources, list):
            raise RuntimeError("Atlassian MCP returned an unexpected resource list")
        matches = [
            resource for resource in resources
            if isinstance(resource, dict) and isinstance(resource.get("url"), str)
            and resource["url"].rstrip("/") == site_url
            and isinstance(resource.get("id"), str) and resource["id"]
        ]
        if len(matches) != 1:
            raise RuntimeError("Configured JIRA_URL does not match exactly one accessible Atlassian site")
        return {"cloud_id": matches[0]["id"]}

    async def list_stories(state: ListState):
        stories: list[StorySummary] = []
        seen_tokens: set[str] = set()
        token = None
        while True:
            args: dict[str, Any] = {
                "cloudId": state["cloud_id"],
                "jql": f'project = "{state["project"]}" AND issuetype = Story ORDER BY created ASC',
                "fields": ["summary"],
                "maxResults": 100,
            }
            if token is not None:
                args["nextPageToken"] = token
            page = await _call_tool(tools["searchJiraIssuesUsingJql"], args)
            if not isinstance(page, dict) or not isinstance(page.get("issues"), list):
                raise RuntimeError("Jira search returned an unexpected page")
            if page.get("warnings") or page.get("warningMessages"):
                raise RuntimeError(f"Jira search returned warnings: {page.get('warnings') or page['warningMessages']}")
            for issue in page["issues"]:
                if not isinstance(issue, dict) or not isinstance(issue.get("key"), str):
                    raise RuntimeError("Jira search returned an issue without a key")
                fields = issue.get("fields")
                if not isinstance(fields, dict) or not isinstance(fields.get("summary"), str):
                    raise RuntimeError(f"Jira search returned an issue without a summary: {issue['key']}")
                stories.append({"key": issue["key"], "title": fields["summary"]})
            next_token = page.get("nextPageToken")
            is_last = page.get("isLast")
            if not next_token and (is_last is True or (is_last is None and "nextPageToken" in page)):
                break
            if not isinstance(next_token, str) or not next_token or is_last is True:
                raise RuntimeError("Jira search did not return an unambiguous pagination state")
            if next_token in seen_tokens:
                raise RuntimeError("Jira search returned a repeated pagination token")
            seen_tokens.add(next_token)
            token = next_token
        return {"stories": stories}

    graph = StateGraph(ListState)
    graph.add_node("resolve_site", resolve_site)
    graph.add_node("list_stories", list_stories)
    graph.add_edge(START, "resolve_site")
    graph.add_edge("resolve_site", "list_stories")
    graph.add_edge("list_stories", END)
    return graph.compile()


async def fetch_project_stories(agent, project: str) -> list[StorySummary]:
    project = project.strip().upper()
    if not PROJECT_KEY.fullmatch(project):
        raise ValueError("Invalid Jira project key")
    result = await agent.ainvoke({"project": project})
    return result["stories"]
