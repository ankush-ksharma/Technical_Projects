import json
import unittest
from unittest.mock import AsyncMock, patch

from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool

from jira_stories import list_agent


def tool_message(name, data, status="success"):
    return ToolMessage(
        name=name, tool_call_id="test", status=status,
        content=json.dumps(data),
    )


class ProjectListTests(unittest.IsolatedAsyncioTestCase):
    async def make_agent(self, pages, resources=None):
        resource_tool = StructuredTool(
            name="getAccessibleAtlassianResources", description="Find sites",
            args_schema={"type": "object", "properties": {}}, coroutine=AsyncMock(),
        )
        search_tool = StructuredTool(
            name="searchJiraIssuesUsingJql", description="Search Jira",
            args_schema={"type": "object", "properties": {}}, coroutine=AsyncMock(),
        )
        resources = resources if resources is not None else [{"url": "https://example.atlassian.net", "id": "site-1"}]
        resource_tool = resource_tool.model_copy(update={
            "ainvoke": AsyncMock(return_value=tool_message(resource_tool.name, resources))
        })
        search_tool = search_tool.model_copy(update={
            "ainvoke": AsyncMock(side_effect=[tool_message(search_tool.name, page) for page in pages])
        })
        with (
            patch.dict("os.environ", {"JIRA_URL": "https://example.atlassian.net"}, clear=True),
            patch.object(list_agent, "load_jira_tools", new_callable=AsyncMock,
                         return_value=[resource_tool, search_tool]),
        ):
            graph = await list_agent.build_list_agent()
        return graph, resource_tool, search_tool

    async def test_paginates_and_returns_every_title(self):
        graph, _, search = await self.make_agent([
            {"issues": [{"key": "PROJ-1", "fields": {"summary": "First"}}],
             "isLast": False, "nextPageToken": "next"},
            {"issues": [{"key": "PROJ-2", "fields": {"summary": "Second"}}], "isLast": True},
        ])
        stories = await list_agent.fetch_project_stories(graph, " proj ")
        self.assertEqual(stories, [
            {"key": "PROJ-1", "title": "First"},
            {"key": "PROJ-2", "title": "Second"},
        ])
        calls = search.ainvoke.await_args_list
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0].args[0]["args"]["jql"],
                         'project = "PROJ" AND issuetype = Story ORDER BY created ASC')
        self.assertEqual(calls[1].args[0]["args"]["nextPageToken"], "next")

    async def test_rejects_ambiguous_pagination_instead_of_partial_results(self):
        graph, _, _ = await self.make_agent([{"issues": [], "isLast": False}])
        with self.assertRaisesRegex(RuntimeError, "pagination"):
            await list_agent.fetch_project_stories(graph, "PROJ")

    async def test_rejects_repeated_cursor(self):
        graph, _, _ = await self.make_agent([
            {"issues": [], "isLast": False, "nextPageToken": "same"},
            {"issues": [], "isLast": False, "nextPageToken": "same"},
        ])
        with self.assertRaisesRegex(RuntimeError, "repeated"):
            await list_agent.fetch_project_stories(graph, "PROJ")

    async def test_site_must_match(self):
        graph, _, search = await self.make_agent([], resources=[{"url": "https://other.example", "id": "other"}])
        with self.assertRaisesRegex(RuntimeError, "JIRA_URL"):
            await list_agent.fetch_project_stories(graph, "PROJ")
        search.ainvoke.assert_not_awaited()

    async def test_invalid_project_does_not_invoke_graph(self):
        graph = AsyncMock()
        with self.assertRaises(ValueError):
            await list_agent.fetch_project_stories(graph, 'PROJ" OR project = X')
        graph.ainvoke.assert_not_awaited()

    async def test_search_warning_is_not_ignored(self):
        graph, _, _ = await self.make_agent([{"issues": [], "isLast": True, "warnings": ["truncated"]}])
        with self.assertRaisesRegex(RuntimeError, "truncated"):
            await list_agent.fetch_project_stories(graph, "PROJ")

    async def test_null_next_token_is_a_final_empty_page(self):
        graph, _, _ = await self.make_agent([{"issues": [], "nextPageToken": None}])
        self.assertEqual(await list_agent.fetch_project_stories(graph, "PROJ"), [])

    async def test_tool_error_is_reported(self):
        tool = StructuredTool(
            name="searchJiraIssuesUsingJql", description="Search Jira",
            args_schema={"type": "object", "properties": {}}, coroutine=AsyncMock(),
        ).model_copy(update={
            "ainvoke": AsyncMock(return_value=tool_message("searchJiraIssuesUsingJql", "No access", status="error"))
        })
        with self.assertRaisesRegex(RuntimeError, "No access"):
            await list_agent._call_tool(tool, {})

    def test_listing_does_not_require_openai_key(self):
        from jira_stories.mcp import check_config
        with patch.dict("os.environ", {
            "JIRA_URL": "https://example.atlassian.net",
            "JIRA_USERNAME": "test@example.com", "JIRA_API_TOKEN": "test-token",
        }, clear=True):
            check_config(require_openai=False)


if __name__ == "__main__":
    unittest.main()
