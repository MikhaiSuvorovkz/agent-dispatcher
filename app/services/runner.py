import asyncio
import logging
import time

from app.agents.base import Agent, AgentError
from app.db import SessionFactory
from app.models import LogLevel, Run, RunLog, RunStatus, utcnow

logger = logging.getLogger(__name__)


async def execute_run(
    run_id: str,
    agent: Agent,
    session_factory: SessionFactory,
    timeout_seconds: float,
) -> None:
    """Run the agent for a queued run and store the outcome and log.

    Called as a background task after the HTTP response is sent, so it opens
    its own database session: the request's session is already closed by then.
    """
    async with session_factory() as session:
        run = await session.get(Run, run_id)
        if run is None:
            logger.warning("Run %s not found, skipping", run_id)
            return

        async def log(message: str, level: LogLevel = LogLevel.INFO) -> None:
            session.add(RunLog(run_id=run_id, level=level, message=message))
            await session.commit()

        async def fail(message: str) -> None:
            run.status = RunStatus.FAILED
            run.error = message
            await log(message, LogLevel.ERROR)

        run.status = RunStatus.RUNNING
        run.started_at = utcnow()
        await log(
            f"Run started: agent={run.agent}, model={run.model}, "
            f"reasoning_effort={run.reasoning_effort}"
        )
        started = time.monotonic()

        try:
            async with asyncio.timeout(timeout_seconds):
                result = await agent.run(run.task, run.model, run.reasoning_effort, log)
        except TimeoutError:
            await fail(f"Run timed out after {timeout_seconds:g} s")
        except AgentError as exc:
            await fail(str(exc))
        except Exception as exc:  # A bug in an agent must end up in the run, not crash the worker.
            logger.exception("Run %s failed with an unexpected error", run_id)
            await fail(f"Unexpected error: {type(exc).__name__}: {exc}")
        else:
            run.status = RunStatus.DONE
            run.result = result
            await log(f"Run finished in {time.monotonic() - started:.2f} s")

        run.finished_at = utcnow()
        await session.commit()
