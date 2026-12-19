import asyncio

from app.agents.base import Agent
from app.models import ReasoningEffort


class EchoAgent(Agent):
    """Stub agent that returns the task back. Needs no API keys or network access."""

    name = "echo"
    description = "Returns the task text back. Works offline, no API key needed."

    def __init__(self, delay_seconds: float = 1.0) -> None:
        # A short delay makes the "running" status observable when testing by hand.
        self._delay_seconds = delay_seconds

    async def run(self, task: str, model: str, reasoning_effort: ReasoningEffort) -> str:
        await asyncio.sleep(self._delay_seconds)
        return f"[echo model={model} reasoning={reasoning_effort}] {task}"
