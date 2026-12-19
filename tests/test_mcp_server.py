"""End-to-end tests: MCP client -> MCP server -> HTTP API (in-process) -> SQLite."""

from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
from mcp import Client

from app.agents import AgentRegistry
from app.agents.echo import EchoAgent
from app.config import Settings
from app.main import create_app
from app.mcp_server import build_server
from tests.conftest import FailingAgent

pytestmark = pytest.mark.anyio


@pytest.fixture
async def mcp_client(settings: Settings) -> AsyncIterator[Client]:
    app = create_app(settings, AgentRegistry([EchoAgent(delay_seconds=0), FailingAgent()]))
    async with app.router.lifespan_context(app):
        # The MCP server talks HTTP to the real app, without opening a network port.
        server = build_server("http://dispatcher.test", httpx2.ASGITransport(app=app))
        async with Client(server) as client:
            yield client


async def call(client: Client, tool: str, **arguments: Any) -> Any:
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    data = result.structured_content
    # A tool that returns a list has its value wrapped as {"result": [...]}.
    return data["result"] if set(data) == {"result"} else data


async def test_lists_all_tools(mcp_client: Client) -> None:
    tools = await mcp_client.list_tools()

    assert {tool.name for tool in tools.tools} == {
        "list_agents",
        "create_run",
        "get_run",
        "list_runs",
        "get_run_logs",
    }


async def test_create_run_and_read_result(mcp_client: Client) -> None:
    created = await call(mcp_client, "create_run", task="Hello", agent="echo", model="m")
    assert created["status"] == "queued"

    run = await call(mcp_client, "get_run", run_id=created["id"], wait_seconds=5)

    assert run["status"] == "done"
    assert "Hello" in run["result"]


async def test_get_run_logs(mcp_client: Client) -> None:
    # ASGITransport, like TestClient, runs the app's background tasks before it returns
    # the response, so the run is already finished here and no waiting is needed.
    created = await call(mcp_client, "create_run", task="Hello", agent="echo", model="m")

    logs = await call(mcp_client, "get_run_logs", run_id=created["id"])

    assert logs[0]["message"].startswith("Run started")


async def test_failed_run_is_visible_to_the_model(mcp_client: Client) -> None:
    created = await call(mcp_client, "create_run", task="Hello", agent="failing", model="m")

    # Finished already (see test_get_run_logs), so get_run needs no wait_seconds.
    run = await call(mcp_client, "get_run", run_id=created["id"])

    assert run["status"] == "failed"
    assert run["error"] == "upstream service is unavailable"


async def test_api_errors_become_tool_errors(mcp_client: Client) -> None:
    result = await mcp_client.call_tool(
        "create_run", {"task": "Hello", "agent": "nope", "model": "m"}
    )

    assert result.is_error
    assert "HTTP 422" in result.content[0].text
    assert "Unknown agent 'nope'" in result.content[0].text


async def test_unreachable_api_becomes_tool_error() -> None:
    async with Client(build_server("http://127.0.0.1:1")) as client:
        result = await client.call_tool("list_agents", {})

    assert result.is_error
    assert "not reachable" in result.content[0].text
