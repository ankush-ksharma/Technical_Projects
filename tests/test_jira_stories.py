import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
from langchain_core.messages import ToolMessage
from langchain_core.tools import StructuredTool
from langchain_core.utils.function_calling import convert_to_openai_tool

from jira_stories import agent, mcp
from jira_stories.models import Story, StoryReport
from jira_stories.output import render
import jira_stories_agent


class JiraStoriesTests(unittest.IsolatedAsyncioTestCase):
    async def test_tool_discovery_exposes_only_allowed_tools(self):
        adapter = MagicMock()
        adapter.list_tools = AsyncMock(return_value=[
            SimpleNamespace(name="getAccessibleAtlassianResources"),
            StructuredTool(
                name="getJiraIssue", description="Get an issue",
                args_schema={"type": "object", "properties": {
                    "fields": {"type": "array", "items": {}}
                }},
                coroutine=AsyncMock(),
            ),
            SimpleNamespace(name="editJiraIssue"),
        ])
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=adapter)
        context.__aexit__ = AsyncMock(return_value=None)
        with (
            patch.dict("os.environ", {"JIRA_USERNAME": "test@example.com", "JIRA_API_TOKEN": "test-token"}),
            patch.object(mcp, "Client") as client,
            patch.object(mcp, "MCPAdapter", return_value=context),
        ):
            tools = await mcp.load_jira_tools()
        self.assertEqual(client.call_args.args, ("https://mcp.atlassian.com/v2/mcp",))
        auth = client.call_args.kwargs["auth"]
        request = httpx2.Request("GET", "https://mcp.atlassian.com/v2/mcp")
        authenticated = next(auth.auth_flow(request))
        self.assertEqual(authenticated.headers["Authorization"], "Basic dGVzdEBleGFtcGxlLmNvbTp0ZXN0LXRva2Vu")
        self.assertEqual([tool.name for tool in tools], ["getAccessibleAtlassianResources", "getJiraIssue"])
        schema = convert_to_openai_tool(tools[1])["function"]["parameters"]
        self.assertEqual(schema["properties"]["fields"]["items"]["type"], "string")

    async def test_untyped_jira_fields_items_are_fixed_without_changing_invocation(self):
        call = AsyncMock(return_value=("issue content", {"source": "jira"}))
        original = StructuredTool(
            name="getJiraIssue",
            description="Get an issue",
            args_schema={
                "type": "object",
                "properties": {
                    "cloudId": {"type": "string"},
                    "issueIdOrKey": {"type": "string"},
                    "fields": {"type": "array", "items": {}},
                    "properties": {"type": "array", "items": {}},
                },
                "required": ["cloudId", "issueIdOrKey"],
            },
            coroutine=call,
            response_format="content_and_artifact",
        )
        tool = mcp._fix_jira_issue_fields_schema(original)
        params = convert_to_openai_tool(tool)["function"]["parameters"]
        self.assertEqual(params["properties"]["fields"]["items"], {"type": "string"})
        self.assertEqual(params["properties"]["properties"]["items"], {"type": "string"})
        self.assertEqual(original.args_schema["properties"]["fields"]["items"], {})
        args = {"cloudId": "cloud-id", "issueIdOrKey": "PROJ-1", "fields": ["summary"]}
        result = await tool.ainvoke({"type": "tool_call", "name": tool.name, "id": "call-1", "args": args})
        call.assert_awaited_once_with(**args)
        self.assertIsInstance(result, ToolMessage)
        self.assertEqual(result.content, "issue content")
        self.assertEqual(result.artifact, {"source": "jira"})

    def test_typed_jira_fields_schema_is_preserved(self):
        tool = StructuredTool(
            name="getJiraIssue", description="Get an issue",
            args_schema={"type": "object", "properties": {
                "fields": {"type": "array", "items": {"type": "string"}}
            }},
            coroutine=AsyncMock(),
        )
        self.assertIs(mcp._fix_jira_issue_fields_schema(tool), tool)

    async def test_missing_allowed_tools_is_reported(self):
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=SimpleNamespace(
            list_tools=AsyncMock(return_value=[SimpleNamespace(name="getJiraIssue")])
        ))
        context.__aexit__ = AsyncMock(return_value=None)
        with (
            patch.dict("os.environ", {"JIRA_USERNAME": "test@example.com", "JIRA_API_TOKEN": "test-token"}),
            patch.object(mcp, "Client"),
            patch.object(mcp, "MCPAdapter", return_value=context),
        ):
            with self.assertRaisesRegex(RuntimeError, "getAccessibleAtlassianResources"):
                await mcp.load_jira_tools()

    def test_api_token_config(self):
        env = {
            "OPENAI_API_KEY": "test", "JIRA_URL": "https://example.atlassian.net",
            "JIRA_USERNAME": "test@example.com", "JIRA_API_TOKEN": "test-token",
        }
        with patch.dict("os.environ", env, clear=True):
            mcp.check_config()

    def test_api_token_config_reports_missing_jira_credentials(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test"}, clear=True):
            with self.assertRaisesRegex(SystemExit, "JIRA_URL.*JIRA_USERNAME.*JIRA_API_TOKEN"):
                mcp.check_config()

    async def test_agent_prompt_uses_configured_jira_site(self):
        with (
            patch.dict("os.environ", {"JIRA_URL": "https://example.atlassian.net"}, clear=True),
            patch.object(agent, "load_jira_tools", new_callable=AsyncMock, return_value=[]),
            patch.object(agent, "ChatOpenAI"),
            patch.object(agent, "create_agent") as create,
        ):
            await agent.build_agent()
        prompt = create.call_args.kwargs["system_prompt"]
        self.assertIn("getAccessibleAtlassianResources", prompt)
        self.assertIn("getJiraIssue", prompt)
        self.assertIn("https://example.atlassian.net", prompt)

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
