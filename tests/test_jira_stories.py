import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from jira_stories import agent, mcp
from jira_stories.models import Story, StoryReport
from jira_stories.output import render
import jira_stories_agent


class JiraStoriesTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_discovery_exposes_only_allowed_tools(self):
        adapter = MagicMock()
        adapter.list_tools = AsyncMock(return_value=[
            SimpleNamespace(name="jira_get_issue"),
            SimpleNamespace(name="jira_search"),
            SimpleNamespace(name="jira_update_issue"),
        ])
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=adapter)
        context.__aexit__ = AsyncMock(return_value=None)
        with patch.object(mcp, "Client"), patch.object(mcp, "MCPAdapter", return_value=context):
            tools = await mcp.load_jira_tools()
        self.assertEqual([tool.name for tool in tools], ["jira_get_issue", "jira_search"])

    async def test_missing_allowed_tools_is_reported(self):
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=SimpleNamespace(
            list_tools=AsyncMock(return_value=[SimpleNamespace(name="jira_update_issue")])
        ))
        context.__aexit__ = AsyncMock(return_value=None)
        with patch.object(mcp, "Client"), patch.object(mcp, "MCPAdapter", return_value=context):
            with self.assertRaisesRegex(RuntimeError, "None of"):
                await mcp.load_jira_tools()

    async def test_fetch_normalizes_ids_and_uses_thread(self):
        report = StoryReport(stories=[Story(key="PROJ-1", found=True)])
        graph = SimpleNamespace(ainvoke=AsyncMock(return_value={"structured_response": report}))
        result = await agent.fetch_stories(graph, [" proj-1 "], thread_id="thread-1")
        self.assertIs(result, report)
        graph.ainvoke.assert_awaited_once_with(
            {"messages": [{"role": "user", "content": "Fetch these user stories.\nIssue IDs: PROJ-1"}]},
            {"configurable": {"thread_id": "thread-1"}},
        )

    async def test_invalid_key_does_not_invoke_agent(self):
        graph = SimpleNamespace(ainvoke=AsyncMock())
        with self.assertRaises(ValueError):
            await agent.fetch_stories(graph, ["not-a-key"])
        graph.ainvoke.assert_not_awaited()

    async def test_cli_json_output(self):
        report = StoryReport(stories=[Story(key="PROJ-1", found=False, error="Not found")])
        output = io.StringIO()
        with (
            patch("sys.argv", ["jira_stories_agent.py", "PROJ-1", "--json"]),
            patch.object(jira_stories_agent, "check_config"),
            patch.object(jira_stories_agent, "build_agent", new_callable=AsyncMock),
            patch.object(jira_stories_agent, "fetch_stories", new_callable=AsyncMock, return_value=report),
            redirect_stdout(output),
        ):
            await jira_stories_agent.main()
        self.assertEqual(StoryReport.model_validate_json(output.getvalue()), report)

    def test_render_reports_failed_and_successful_stories(self):
        text = render(StoryReport(stories=[
            Story(key="PROJ-1", found=False, error="Not found"),
            Story(key="PROJ-2", found=True, title="Example", acceptance_criteria=["Works"]),
        ]))
        self.assertIn("Not fetched: Not found", text)
        self.assertIn("PROJ-2 - Example", text)
        self.assertIn("- Works", text)


if __name__ == "__main__":
    unittest.main()
