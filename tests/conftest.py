from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.agents import Agent, AgentRegistry
from app.agents.echo import EchoAgent
from app.config import Settings
from app.main import create_app
from app.models import ReasoningEffort


class FailingAgent(Agent):
    """Test-only agent that always raises, to check the `failed` path."""

    name = "failing"
    description = "Always fails."

    async def run(self, task: str, model: str, reasoning_effort: ReasoningEffort) -> str:
        raise RuntimeError("something went wrong")


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """A test client backed by a fresh SQLite file for every test."""
    settings = Settings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'test.db'}")
    registry = AgentRegistry([EchoAgent(delay_seconds=0), FailingAgent()])
    # The `with` block runs the app's startup (table creation) and shutdown.
    with TestClient(create_app(settings, registry)) as test_client:
        yield test_client
