import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents import Agent, AgentRegistry
from app.agents.base import AgentError, LogFn
from app.agents.echo import EchoAgent
from app.config import Settings
from app.main import create_app
from app.models import ReasoningEffort


class FailingAgent(Agent):
    """Fails the way a real agent would: with an AgentError."""

    name = "failing"
    description = "Always fails with an AgentError."

    async def run(
        self, task: str, model: str, reasoning_effort: ReasoningEffort, log: LogFn
    ) -> str:
        raise AgentError("upstream service is unavailable")


class CrashingAgent(Agent):
    """Has a bug: raises an unexpected exception."""

    name = "crashing"
    description = "Always raises an unexpected exception."

    async def run(
        self, task: str, model: str, reasoning_effort: ReasoningEffort, log: LogFn
    ) -> str:
        raise RuntimeError("something went wrong")


class InnerTimeoutAgent(Agent):
    """Has a bug: its own code raises TimeoutError long before the run deadline."""

    name = "inner-timeout"
    description = "Raises TimeoutError by itself."

    async def run(
        self, task: str, model: str, reasoning_effort: ReasoningEffort, log: LogFn
    ) -> str:
        raise TimeoutError("socket read timed out")


class SlowAgent(Agent):
    """Takes longer than the run timeout used in tests."""

    name = "slow"
    description = "Never finishes in time."

    async def run(
        self, task: str, model: str, reasoning_effort: ReasoningEffort, log: LogFn
    ) -> str:
        await asyncio.sleep(10)
        return "too late"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # _env_file=None: do not read the developer's local .env in tests.
    return Settings(
        _env_file=None,
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}",
        run_timeout_seconds=0.2,
        openrouter_api_key=None,
    )


@pytest.fixture
def registry() -> AgentRegistry:
    return AgentRegistry(
        [
            EchoAgent(delay_seconds=0),
            FailingAgent(),
            CrashingAgent(),
            InnerTimeoutAgent(),
            SlowAgent(),
        ]
    )


@pytest.fixture
def client(settings: Settings, registry: AgentRegistry) -> Iterator[TestClient]:
    """A test client backed by a fresh SQLite file for every test."""
    # The `with` block runs the app's startup (table creation) and shutdown.
    with TestClient(create_app(settings, registry)) as test_client:
        yield test_client
