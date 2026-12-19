from abc import ABC, abstractmethod
from typing import ClassVar

from app.models import ReasoningEffort


class Agent(ABC):
    """Common interface for all agents.

    To add a new agent, subclass this, set `name` and `description`,
    implement `run`, and register an instance in `build_default_registry`.
    """

    name: ClassVar[str]
    description: ClassVar[str]

    @abstractmethod
    async def run(self, task: str, model: str, reasoning_effort: ReasoningEffort) -> str:
        """Execute the task and return the result text. Raise an exception on failure."""
