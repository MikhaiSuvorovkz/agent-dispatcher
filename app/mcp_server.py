"""MCP server that lets an AI model use the dispatcher through its HTTP API.

It is a thin adapter: every tool is one call to the REST API, so the API stays
the single source of truth. Runs over stdio:

    DISPATCHER_URL=http://127.0.0.1:8000 uv run python -m app.mcp_server
"""

import asyncio
import os
from typing import Any

import httpx2
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.models import ReasoningEffort, RunStatus
from app.schemas import AgentRead, RunLogRead, RunRead

DEFAULT_DISPATCHER_URL = "http://127.0.0.1:8000"
FINISHED_STATUSES = {RunStatus.DONE, RunStatus.FAILED}
POLL_INTERVAL_SECONDS = 0.5
MAX_WAIT_SECONDS = 120.0


def build_server(
    base_url: str = DEFAULT_DISPATCHER_URL,
    transport: httpx2.AsyncBaseTransport | None = None,
) -> MCPServer:
    """Create the MCP server. Tests pass a transport that talks to the app in-process."""
    server = MCPServer(
        name="agent-dispatcher",
        instructions=(
            "Dispatches tasks to AI agents. Call list_agents to see what is available, "
            "create_run to start a task, then get_run (optionally with wait_seconds) "
            "to read its status and result."
        ),
    )

    async def call_api(method: str, path: str, **kwargs: Any) -> Any:
        try:
            async with httpx2.AsyncClient(
                base_url=base_url, timeout=30, transport=transport
            ) as client:
                response = await client.request(method, path, **kwargs)
        except httpx2.RequestError as exc:
            raise ToolError(
                f"Agent Dispatcher is not reachable at {base_url} ({type(exc).__name__})"
            ) from exc

        if response.is_error:
            try:
                detail = response.json()["detail"]
            except (ValueError, KeyError, TypeError):
                detail = response.text[:200]
            raise ToolError(f"Agent Dispatcher returned HTTP {response.status_code}: {detail}")
        return response.json()

    @server.tool()
    async def list_agents() -> list[AgentRead]:
        """List the agents that can execute runs."""
        data = await call_api("GET", "/agents")
        return [AgentRead.model_validate(item) for item in data]

    @server.tool()
    async def create_run(
        task: str,
        agent: str,
        model: str,
        reasoning_effort: ReasoningEffort = ReasoningEffort.MEDIUM,
    ) -> RunRead:
        """Start a run: the agent executes the task in the background.

        `model` is passed to the agent as is (any value works for `echo`; an
        OpenRouter model id like `provider/model` for `openrouter`).
        Returns the run in the `queued` state; use get_run to read the result.
        """
        data = await call_api(
            "POST",
            "/runs",
            json={
                "task": task,
                "agent": agent,
                "model": model,
                "reasoning_effort": reasoning_effort,
            },
        )
        return RunRead.model_validate(data)

    @server.tool()
    async def get_run(run_id: str, wait_seconds: float = 0) -> RunRead:
        """Get a run's status, result or error.

        With `wait_seconds` > 0, waits up to that long (max 120) for the run
        to finish before returning, so there is no need to poll.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + min(max(wait_seconds, 0), MAX_WAIT_SECONDS)
        while True:
            run = RunRead.model_validate(await call_api("GET", f"/runs/{run_id}"))
            if run.status in FINISHED_STATUSES or loop.time() >= deadline:
                return run
            await asyncio.sleep(POLL_INTERVAL_SECONDS)

    @server.tool()
    async def list_runs(limit: int = 20) -> list[RunRead]:
        """List recent runs, newest first."""
        data = await call_api("GET", "/runs", params={"limit": limit})
        return [RunRead.model_validate(item) for item in data]

    @server.tool()
    async def get_run_logs(run_id: str) -> list[RunLogRead]:
        """Get the log lines of a run, oldest first."""
        data = await call_api("GET", f"/runs/{run_id}/logs")
        return [RunLogRead.model_validate(item) for item in data]

    return server


def main() -> None:
    build_server(os.environ.get("DISPATCHER_URL", DEFAULT_DISPATCHER_URL)).run()


if __name__ == "__main__":
    main()
