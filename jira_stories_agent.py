"""Fetch Jira stories by ID.

Setup:
    conda create -n jira-langgraph python=3.12
    conda activate jira-langgraph
    pip install "langchain[mcp]>=1.4.0" langchain-openai python-dotenv

Set OPENAI_API_KEY, JIRA_URL, JIRA_USERNAME (Atlassian email) and JIRA_API_TOKEN
in the environment or .env. The token must have Atlassian MCP Jira read access,
and your organization must allow MCP API-token authentication.
This hosted server is for Atlassian Cloud, not Jira Server/Data Center.
For deployments, supply credentials through a secret manager, not source control.

Run:
    python jira_stories_agent.py PROJ-101 PROJ-102
    python jira_stories_agent.py PROJ-101 --json
    python jira_list_stories.py PROJ  # list story IDs and titles in a project

For reuse, import build_agent and fetch_stories from jira_stories.agent and
StoryReport from jira_stories.models. Reuse a thread_id for follow-up questions.

    from dotenv import load_dotenv
    from jira_stories.agent import build_agent, fetch_stories
    from jira_stories.mcp import check_config

    async def example():
        load_dotenv()
        check_config()
        agent = await build_agent()
        report = await fetch_stories(agent, ["PROJ-101"], thread_id="session-1")
        print(report.model_dump_json(indent=2))
"""

import argparse
import asyncio
import warnings

from dotenv import load_dotenv
from langchain_core._api import LangChainBetaWarning

# Preserve the CLI's existing warning behavior for the beta MCP integration.
warnings.filterwarnings("ignore", category=LangChainBetaWarning)

from jira_stories.agent import ISSUE_KEY, SYSTEM_PROMPT, build_agent, fetch_stories  # noqa: E402
from jira_stories.mcp import ALLOWED_TOOLS, MCP_URL, check_config  # noqa: E402
from jira_stories.models import Story, StoryReport  # noqa: E402
from jira_stories.output import render  # noqa: E402

load_dotenv()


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
