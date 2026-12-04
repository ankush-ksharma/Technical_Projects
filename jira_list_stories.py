"""List all visible Jira stories in a project using the Atlassian MCP server.

Run: python jira_list_stories.py PROJ [--json]
Uses the same Jira Cloud credentials and conda environment as jira_stories_agent.py.
The token also needs Atlassian MCP Jira search permission.
This deterministic graph does not require an OpenAI API key.
"""

import argparse
import asyncio
import json

from dotenv import load_dotenv

from jira_stories.list_agent import build_list_agent, fetch_project_stories
from jira_stories.mcp import check_config


async def main():
    parser = argparse.ArgumentParser(description="List Jira stories in a project.")
    parser.add_argument("project", help="Jira project key, e.g. PROJ")
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    args = parser.parse_args()
    load_dotenv()
    check_config(require_openai=False)
    agent = await build_list_agent()
    stories = await fetch_project_stories(agent, args.project)
    if args.json:
        print(json.dumps(stories, indent=2))
    else:
        for story in stories:
            print(f"{story['key']} - {story['title']}")
        if not stories:
            print("No visible stories found.")


if __name__ == "__main__":
    asyncio.run(main())
