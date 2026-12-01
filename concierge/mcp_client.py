"""Small sync wrapper around the MCP stdio client.

Each call starts the server process, does one request and closes it.
That is slower than keeping a session open, but it keeps the code simple
and works fine with Streamlit's rerun model.
"""
import asyncio
import json
import os
import sys
from functools import lru_cache

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_server.store import ROOT


def _server():
    # pass our env through so HOSTEL_NOW / HOSTEL_RUN_DIR reach the server
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "mcp_server.server"],
        cwd=str(ROOT),
        env=dict(os.environ),
    )


async def _list_tools():
    async with stdio_client(_server()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.list_tools()
            return [
                {"name": t.name, "description": t.description, "input_schema": t.inputSchema}
                for t in result.tools
            ]


async def _call_tool(name, args):
    async with stdio_client(_server()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(name, args)
            text = "\n".join(c.text for c in result.content if hasattr(c, "text"))
            if result.isError:
                return json.dumps({"ok": False, "error": text})
            return text


@lru_cache
def list_tools():
    return asyncio.run(_list_tools())


def call_tool(name, args):
    try:
        return asyncio.run(_call_tool(name, args))
    except Exception as e:
        return json.dumps({"ok": False, "error": f"Tool server error: {e}"})
