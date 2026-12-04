"""Build and invoke the LangGraph-based Jira story agent."""

import os
import re
import uuid

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import InMemorySaver

from jira_stories.mcp import load_jira_tools
from jira_stories.models import StoryReport

ISSUE_KEY = re.compile(r"^[A-Z][A-Z0-9_]+-\d+$")

SYSTEM_PROMPT = """You are a JIRA assistant that fetches user stories by issue ID.

- Call getAccessibleAtlassianResources to find the cloudId for the configured Jira site.
  Match the site URL exactly, ignoring a trailing slash. If it is not accessible or the match
  is ambiguous, report the error for each requested ID; do not choose a different site.
- For each issue ID the user gives you, call getJiraIssue once with that cloudId.
- Acceptance criteria are usually inside the description. If there are none, leave the list empty.
- Never guess or invent story content. If a tool returns an error for an ID, set found=false and put the reason in error.
"""


async def build_agent():
    tools = await load_jira_tools()
    settings = {"model": os.getenv("OPENAI_MODEL", "gpt-4.1-mini"), "use_responses_api": False}
    if os.getenv("OPENAI_REASONING_EFFORT"):
        settings["reasoning_effort"] = os.getenv("OPENAI_REASONING_EFFORT")

    return create_agent(
        ChatOpenAI(**settings),
        tools,
        system_prompt=f"{SYSTEM_PROMPT}\nConfigured Jira site URL: {os.environ['JIRA_URL']}",
        response_format=StoryReport,
        middleware=[
            ModelCallLimitMiddleware(run_limit=8),
            ToolCallLimitMiddleware(run_limit=20),
        ],
        checkpointer=InMemorySaver(),
        name="jira_story_agent",
    )


async def fetch_stories(agent, issue_ids, question="Fetch these user stories.", thread_id=None):
    """Return a StoryReport; reuse thread_id for follow-up questions."""
    ids = [i.strip().upper() for i in issue_ids]
    bad = [i for i in ids if not ISSUE_KEY.match(i)]
    if bad:
        raise ValueError(f"Not valid JIRA issue keys (expected like PROJ-123): {bad}")

    text = question + (f"\nIssue IDs: {', '.join(ids)}" if ids else "")
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    result = await agent.ainvoke({"messages": [{"role": "user", "content": text}]}, config)
    return result["structured_response"]
