from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import ClassVar

from app.models import ReasoningEffort

# Function an agent calls to add a line to the run's log.
LogFn = Callable[[str], Awaitable[None]]


class AgentError(Exception):
    """An expected agent failure (bad upstream response, timeout, ...).

    Its message is stored in the run and shown to the client as is,
    so it must be short and must not contain secrets.
    """


class Agent(ABC):
    """Common interface for all agents.

    To add a new agent, subclass this, set `name` and `description`,
    implement `run`, and register an instance in `build_default_registry`.
    """

    name: ClassVar[str]
    description: ClassVar[str]

    @abstractmethod
    async def run(
        self,
        task: str,
        model: str,
        reasoning_effort: ReasoningEffort,
        log: LogFn,
    ) -> str:
        """Execute the task and return the result text.

        Raise `AgentError` for expected failures.
        """
