from collections.abc import Iterable
from typing import Annotated

from fastapi import Depends, Request

from app.agents.base import Agent
from app.agents.echo import EchoAgent
from app.config import Settings


class AgentRegistry:
    """Keeps the available agents, looked up by name."""

    def __init__(self, agents: Iterable[Agent] = ()) -> None:
        self._agents: dict[str, Agent] = {}
        for agent in agents:
            self.register(agent)

    def register(self, agent: Agent) -> None:
        if agent.name in self._agents:
            raise ValueError(f"Agent '{agent.name}' is already registered")
        self._agents[agent.name] = agent

    def get(self, name: str) -> Agent | None:
        return self._agents.get(name)

    def all(self) -> list[Agent]:
        return list(self._agents.values())


def build_default_registry(settings: Settings) -> AgentRegistry:
    return AgentRegistry([EchoAgent()])


def get_registry(request: Request) -> AgentRegistry:
    return request.app.state.agents


RegistryDep = Annotated[AgentRegistry, Depends(get_registry)]
