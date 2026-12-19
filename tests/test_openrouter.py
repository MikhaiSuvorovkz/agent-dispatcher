import json
from collections.abc import Callable

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.agents import AgentRegistry
from app.agents.base import AgentError
from app.agents.openrouter import OpenRouterAgent
from app.agents.registry import build_default_registry
from app.config import Settings
from app.main import create_app
from app.models import ReasoningEffort

pytestmark = pytest.mark.anyio

Handler = Callable[[httpx2.Request], httpx2.Response]


async def no_log(message: str) -> None:
    pass


def make_agent(handler: Handler, api_key: str = "test-key") -> OpenRouterAgent:
    return OpenRouterAgent(
        api_key=api_key,
        base_url="https://openrouter.test/api/v1",
        timeout_seconds=5,
        transport=httpx2.MockTransport(handler),
    )


async def run_agent(agent: OpenRouterAgent) -> str:
    return await agent.run("What is 2+2?", "some/model", ReasoningEffort.HIGH, no_log)


async def test_returns_answer_and_sends_expected_request() -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(
            200,
            json={
                "choices": [{"message": {"role": "assistant", "content": "4"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1},
            },
        )

    answer = await run_agent(make_agent(handler))

    assert answer == "4"
    request = seen[0]
    assert str(request.url) == "https://openrouter.test/api/v1/chat/completions"
    assert request.headers["Authorization"] == "Bearer test-key"
    body = json.loads(request.content)
    assert body["model"] == "some/model"
    assert body["messages"] == [{"role": "user", "content": "What is 2+2?"}]
    assert body["reasoning"] == {"effort": "high"}


async def test_writes_token_usage_to_log() -> None:
    lines: list[str] = []

    async def log(message: str) -> None:
        lines.append(message)

    agent = make_agent(
        lambda request: httpx2.Response(
            200,
            json={
                "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            },
        )
    )
    await agent.run("task", "some/model", ReasoningEffort.LOW, log)

    assert lines[0] == "Sending request to OpenRouter (model=some/model)"
    assert "12 prompt tokens" in lines[1]


async def test_http_error_is_reported_with_upstream_message() -> None:
    agent = make_agent(
        lambda request: httpx2.Response(401, json={"error": {"message": "Invalid API key"}})
    )

    with pytest.raises(AgentError, match="HTTP 401: Invalid API key"):
        await run_agent(agent)


async def test_error_in_successful_response_is_reported() -> None:
    agent = make_agent(
        lambda request: httpx2.Response(200, json={"error": {"message": "Provider failed"}})
    )

    with pytest.raises(AgentError, match="Provider failed"):
        await run_agent(agent)


async def test_timeout_is_reported() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timed out", request=request)

    with pytest.raises(AgentError, match="did not respond within 5 s"):
        await run_agent(make_agent(handler))


async def test_network_error_is_reported() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    with pytest.raises(AgentError, match="Could not reach OpenRouter"):
        await run_agent(make_agent(handler))


async def test_unexpected_response_format_is_reported() -> None:
    agent = make_agent(lambda request: httpx2.Response(200, json={"something": "else"}))

    with pytest.raises(AgentError, match="unexpected format"):
        await run_agent(agent)


async def test_error_as_plain_string_is_reported() -> None:
    agent = make_agent(lambda request: httpx2.Response(200, json={"error": "Rate limited"}))

    with pytest.raises(AgentError, match="OpenRouter returned an error: Rate limited"):
        await run_agent(agent)


async def test_empty_answer_is_reported() -> None:
    agent = make_agent(
        lambda request: httpx2.Response(200, json={"choices": [{"message": {"content": ""}}]})
    )

    with pytest.raises(AgentError, match="empty answer"):
        await run_agent(agent)


async def test_non_json_response_is_reported() -> None:
    agent = make_agent(lambda request: httpx2.Response(200, text="<html>Bad Gateway</html>"))

    with pytest.raises(AgentError, match="not JSON"):
        await run_agent(agent)


def test_api_key_never_reaches_run_error_or_logs(settings: Settings) -> None:
    secret = "sk-or-test-secret-0123456789"

    def handler(request: httpx2.Request) -> httpx2.Response:
        # Even an upstream that echoes the request headers back must not leak the key.
        return httpx2.Response(401, text=f"Unauthorized: {request.headers['Authorization']}")

    registry = AgentRegistry([make_agent(handler, api_key=secret)])
    with TestClient(create_app(settings, registry)) as client:
        run_id = client.post(
            "/runs", json={"task": "Hi", "agent": "openrouter", "model": "some/model"}
        ).json()["id"]
        run = client.get(f"/runs/{run_id}").json()
        logs = client.get(f"/runs/{run_id}/logs").json()

    assert run["status"] == "failed"
    assert "HTTP 401" in run["error"]
    assert secret not in run["error"]
    assert all(secret not in line["message"] for line in logs)


def test_openrouter_is_registered_only_with_api_key() -> None:
    without_key = build_default_registry(Settings(_env_file=None, openrouter_api_key=None))
    with_key = build_default_registry(
        Settings(_env_file=None, openrouter_api_key=SecretStr("key"))
    )

    assert [a.name for a in without_key.all()] == ["echo"]
    assert [a.name for a in with_key.all()] == ["echo", "openrouter"]
