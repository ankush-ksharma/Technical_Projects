"""Fetch JIRA user stories by issue ID with a LangChain/LangGraph agent and the JIRA MCP server.

- MCP client: langchain.mcp.MCPAdapter (langchain[mcp]>=1.4, built on FastMCP)
- Agent:      langchain.agents.create_agent, which returns a compiled LangGraph graph
- MCP server: mcp-atlassian, started over stdio with uvx (needs uv installed)
- Only the read-only tools jira_get_issue and jira_search are given to the model.

Setup (kept apart from the hostel app, which pins mcp<2 while langchain[mcp] needs mcp 2.x):
    conda create -n jira-langgraph python=3.12
    conda activate jira-langgraph
    pip install "langchain[mcp]>=1.4.0" langchain-openai python-dotenv

.env needs: OPENAI_API_KEY, JIRA_URL, JIRA_USERNAME, JIRA_API_TOKEN
(for Server/Data Center use JIRA_PERSONAL_TOKEN instead of username + token).

Run:
    python jira_stories_agent.py PROJ-101 PROJ-102
    python jira_stories_agent.py PROJ-101 --json
"""
import argparse
import asyncio
import os
import re
import shutil
import sys
import uuid
import warnings

from dotenv import load_dotenv  # noqa: E402
from fastmcp.client import Client  # noqa: E402
from langchain.agents import create_agent  # noqa: E402
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware  # noqa: E402
from langchain_core._api import LangChainBetaWarning  # noqa: E402

# langchain.mcp is in beta. LangChain adds its own warning filter on import, so set ours after it.
warnings.filterwarnings("ignore", category=LangChainBetaWarning)

from langchain.mcp import MCPAdapter  # noqa: E402
from langchain_openai import ChatOpenAI  # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

load_dotenv()

# Only read-only tools: the model can never create or change a JIRA issue.
ALLOWED_TOOLS = {"jira_get_issue", "jira_search"}
ISSUE_KEY = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")
JIRA_ENV_KEYS = ["JIRA_URL", "JIRA_USERNAME", "JIRA_API_TOKEN", "JIRA_PERSONAL_TOKEN",
                 "JIRA_SSL_VERIFY", "JIRA_PROJECTS_FILTER"]

SYSTEM_PROMPT = """You are a JIRA assistant that fetches user stories by issue ID.

- For each issue ID the user gives you, call jira_get_issue once, asking only for the fields you need:
  fields="summary,description,status,priority,assignee,reporter,labels,issuetype,parent,components,fixVersions"
- Acceptance criteria are usually inside the description. If there are none, leave the list empty.
- Only use jira_search if the user asks for a JQL search.
- Never guess or invent story content. If a tool returns an error for an ID, set found=false and put the reason in error.
"""


# ---------- output schema ----------

class Story(BaseModel):
    key: str = Field(description="JIRA issue key, e.g. PROJ-101")
    found: bool = Field(description="False if the issue could not be fetched (not found, no permission ...)")
    error: str | None = Field(default=None, description="Reason when found is False")
    title: str | None = Field(default=None, description="Issue summary")
    issue_type: str | None = None
    status: str | None = None
    priority: str | None = None
    assignee: str | None = None
    reporter: str | None = None
    description: str | None = Field(default=None, description="Short, faithful summary of the description")
    acceptance_criteria: list[str] = Field(default_factory=list, description="Empty if none are present")
    labels: list[str] = Field(default_factory=list)
    components: list[str] = Field(default_factory=list)


class StoryReport(BaseModel):
    stories: list[Story]


# ---------- MCP + agent ----------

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
    # Standard MCP config shape. command/args means the transport is stdio.
    return {
        "mcpServers": {
            "jira": {
                "command": "uvx",
                "args": ["mcp-atlassian"],
                "env": {
                    **{k: os.environ[k] for k in JIRA_ENV_KEYS if os.getenv(k)},
                    "PATH": os.environ["PATH"],          # so uvx can find uv / python
                    "HOME": os.environ.get("HOME", ""),  # uv cache
                },
            }
        }
    }


async def build_agent():
    # mode="legacy" skips the server/discover probe, which mcp-atlassian does not support
    # (it would only add error noise to the logs).
    async with MCPAdapter(Client(mcp_config(), mode="legacy")) as adapter:
        all_tools = await adapter.list_tools()
    # The tools keep their client, so they stay callable after the adapter closes.
    tools = [t for t in all_tools if t.name in ALLOWED_TOOLS]
    if not tools:
        raise RuntimeError(f"None of {sorted(ALLOWED_TOOLS)} found. Server tools: {sorted(t.name for t in all_tools)}")

    settings = {"model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"), "use_responses_api": False}
    if os.getenv("OPENAI_REASONING_EFFORT"):  # needed for gpt-5.x models
        settings["reasoning_effort"] = os.getenv("OPENAI_REASONING_EFFORT")

    return create_agent(
        ChatOpenAI(**settings),
        tools,
        system_prompt=SYSTEM_PROMPT,
        response_format=StoryReport,
        middleware=[
            ModelCallLimitMiddleware(run_limit=8),   # stop runaway loops
            ToolCallLimitMiddleware(run_limit=20),
        ],
        checkpointer=InMemorySaver(),
        name="jira_story_agent",
    )


async def fetch_stories(agent, issue_ids, question="Fetch these user stories.", thread_id=None):
    """Run the agent for the issue IDs and return a StoryReport. Reuse thread_id for follow-ups."""
    ids = [i.strip().upper() for i in issue_ids]
    bad = [i for i in ids if not ISSUE_KEY.match(i)]
    if bad:
        raise ValueError(f"Not valid JIRA issue keys (expected like PROJ-123): {bad}")

    text = question + (f"\nIssue IDs: {', '.join(ids)}" if ids else "")
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    result = await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, config)
    return result["structured_response"]


# ---------- output ----------

def render(report):
    out = []
    for s in report.stories:
        if not s.found:
            out.append(f"{s.key}\n  Not fetched: {s.error}\n")
            continue
        criteria = "\n".join(f"    - {c}" for c in s.acceptance_criteria) or "    - not found"
        out.append(
            f"{s.key} - {s.title}\n"
            f"  Type / Status / Priority: {s.issue_type} / {s.status} / {s.priority}\n"
            f"  Assignee / Reporter:      {s.assignee} / {s.reporter}\n"
            f"  Description: {s.description}\n"
            f"  Acceptance criteria:\n{criteria}\n"
            f"  Labels / Components: {', '.join(s.labels) or '-'} / {', '.join(s.components) or '-'}\n"
        )
    return "\n".join(out)


async def main():
    parser = argparse.ArgumentParser(description="Fetch JIRA user stories by issue ID.")
    parser.add_argument("issue_ids", nargs="+", help="e.g. PROJ-101 PROJ-102")
    parser.add_argument("--json", action="store_true", help="print the structured result as JSON")
    args = parser.parse_args()

    check_config()
    agent = await build_agent()
    report = await fetch_stories(agent, args.issue_ids)
    print(report.model_dump_json(indent=2) if args.json else render(report))


if __name__ == "__main__":
    asyncio.run(main())
