import asyncio
import logging
import time

from sqlalchemy import select

from app.agents.base import Agent, AgentError
from app.db import SessionFactory
from app.models import LogLevel, Run, RunLog, RunStatus, utcnow

logger = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "Interrupted: the service restarted before the run finished"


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
            # Status, error and finish time are committed together with the last log line,
            # so a client never sees a finished run without `finished_at`.
            run.status = RunStatus.FAILED
            run.error = message
            run.finished_at = utcnow()
            await log(message, LogLevel.ERROR)

        async def fail_unexpected(exc: Exception) -> None:
            # A bug in an agent must end up in the run, not crash the worker.
            # The exception text may contain anything (URLs, payloads, secrets), so it goes
            # only to the server log; the client sees just the exception type.
            logger.error("Run %s failed with an unexpected error", run_id, exc_info=exc)
            await fail(f"Unexpected error: {type(exc).__name__}")

        run.status = RunStatus.RUNNING
        run.started_at = utcnow()
        await log(
            f"Run started: agent={run.agent}, model={run.model}, "
            f"reasoning_effort={run.reasoning_effort}"
        )
        started = time.monotonic()

        try:
            async with asyncio.timeout(timeout_seconds) as deadline:
                result = await agent.run(run.task, run.model, run.reasoning_effort, log)
        except TimeoutError as exc:
            # Tell our own deadline apart from a TimeoutError raised inside the agent.
            if deadline.expired():
                await fail(f"Run timed out after {timeout_seconds:g} s")
            else:
                await fail_unexpected(exc)
        except AgentError as exc:
            await fail(str(exc))
        except Exception as exc:
            await fail_unexpected(exc)
        else:
            run.status = RunStatus.DONE
            run.result = result
            run.finished_at = utcnow()
            await log(f"Run finished in {time.monotonic() - started:.2f} s")


async def fail_interrupted_runs(session_factory: SessionFactory) -> int:
    """Mark runs left `queued` or `running` by a previous process as failed.

    Background tasks live in the process memory, so after a restart nobody will
    finish these runs. Called once at startup; assumes a single API process.
    Returns the number of runs that were marked.
    """
    async with session_factory() as session:
        runs = await session.scalars(
            select(Run).where(Run.status.in_([RunStatus.QUEUED, RunStatus.RUNNING]))
        )
        count = 0
        for run in runs:
            run.status = RunStatus.FAILED
            run.error = INTERRUPTED_MESSAGE
            run.finished_at = utcnow()
            session.add(RunLog(run_id=run.id, level=LogLevel.ERROR, message=INTERRUPTED_MESSAGE))
            count += 1
        await session.commit()

    if count:
        logger.warning("Marked %d interrupted run(s) as failed", count)
    return count
