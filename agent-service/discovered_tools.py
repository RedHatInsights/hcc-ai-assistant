import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import McpError
from mcp.types import TextContent
from pydantic_ai import FunctionToolset, ModelRetry

DISCOVERY = "mcp-discovery-server"
NOTIFICATIONS = "notifications-mcp-server"
logger = logging.getLogger(__name__)


@asynccontextmanager
async def connect(server, caller_headers):
    """Yield an initialized MCP session for the configured server URL.

    Forward only headers named in the server configuration. The session,
    transport, and HTTP client are closed when the caller leaves the context.
    """
    headers = {name: caller_headers[name] for name in server.get(
        "headers", []) if name in caller_headers}
    async with (
        httpx.AsyncClient(headers=headers, follow_redirects=False, trust_env=False) as client,
        streamable_http_client(server["url"], http_client=client) as (reader, writer, _),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        yield session


def turn_tools(servers, caller_headers, tool_calls: list[dict[str, str]], caller_username: str):
    """Build discovery and execution tools that share recommendations for one turn.

    Shared and caller-scoped discovery refresh their own recommendations. Execution
    checks the downstream server's current tool list using the caller's headers.
    """
    recommended = set()

    async def call(session, server_name, tool_name, arguments):
        # Record invocations, not recommendations, arguments or results.
        # TODO: TO BE REMOVED LATER
        tool_calls.append({"server_name": server_name, "tool_name": tool_name})
        return await session.call_tool(tool_name, arguments)

    async def recommend_tools(task: str, limit: int = 5) -> list[dict]:
        """Find tools for this task before trying to execute one."""
        recommended.intersection_update(
            (server, tool) for server, tool in recommended
            if servers[server].get("discovery_mode") == "caller"
        )
        if DISCOVERY not in servers:
            return []
        async with connect(servers[DISCOVERY], caller_headers) as session:
            result = await call(session, DISCOVERY, "recommend_tools", {"task": task, "limit": limit})
        if result.isError or len(result.content) != 1 or not isinstance(result.content[0], TextContent):
            return []
        text = result.content[0].text
        if not text.startswith("Recommended "):
            return []
        try:
            capabilities = json.loads(text.rpartition("\n\n")[2])
        except ValueError:
            return []
        choices = []
        for item in capabilities if isinstance(capabilities, list) else []:
            if not isinstance(item, dict):
                continue
            server, tool = item.get("server_name"), item.get("tool_name")
            if isinstance(server, str) and server in servers and server != DISCOVERY and isinstance(tool, str) and tool:
                if servers[server].get("discovery_mode") == "caller":
                    continue
                recommended.add((server, tool))
                choices.append({key: item[key] for key in ("server_name", "tool_name", "description", "input_schema")
                                if key in item})
        return choices

    async def execute_tool(server_name: str, tool_name: str, arguments: dict[str, Any]) -> str:
        """Call an exact recommended server and tool with its input arguments."""
        if (server_name, tool_name) not in recommended:
            raise ModelRetry("Select a tool recommended for this turn.")
        result = None
        async with connect(servers[server_name], caller_headers) as session:
            cursor = None
            while True:
                page = await session.list_tools(cursor=cursor)
                if any(tool.name == tool_name for tool in page.tools):
                    try:
                        result = await call(session, server_name, tool_name, arguments)
                    except McpError as error:
                        if error.error.message.strip().casefold() == "permission denied":
                            return "Permission denied for this tool."
                        return "The downstream tool could not complete the request."
                    break
                cursor = page.nextCursor
                if not cursor:
                    break
        if result is None:
            raise ModelRetry("The recommended tool is no longer available.")
        if result.isError:
            raise ModelRetry("The downstream tool returned an error.")
        if result.structuredContent is not None:
            return json.dumps(result.structuredContent)
        return "\n".join(block.text for block in result.content if isinstance(block, TextContent))

    async def list_notifications_tools() -> list[dict]:
        """Find Notifications tools available to the current user before executing one."""
        choices = []
        try:
            async with asyncio.timeout(10), connect(servers[NOTIFICATIONS], caller_headers) as session:
                cursor = None
                while True:
                    page = await session.list_tools(cursor=cursor)
                    choices.extend({
                        "server_name": NOTIFICATIONS,
                        "tool_name": tool.name,
                        "description": tool.description or "",
                        "input_schema": tool.inputSchema,
                    } for tool in page.tools)
                    cursor = page.nextCursor
                    if not cursor:
                        break
        except (TimeoutError, httpx.HTTPError, McpError, ExceptionGroup):
            logger.warning("Caller-scoped Notifications MCP discovery failed")
            choices = []
        recommended.difference_update({item for item in recommended if item[0] == NOTIFICATIONS})
        recommended.update((NOTIFICATIONS, choice["tool_name"]) for choice in choices)
        return choices

    async def get_current_username() -> str:
        """Return the authenticated caller's HCC username, not their roles or permissions."""
        return caller_username

    tools = [recommend_tools, execute_tool, get_current_username]
    notifications = servers.get(NOTIFICATIONS, {})
    if (notifications.get("discovery_mode") == "caller" and caller_headers.get("x-rh-identity")
            and "x-rh-identity" in [name.lower() for name in notifications.get("headers", [])]):
        tools.append(list_notifications_tools)
    return FunctionToolset(tools=tools)
