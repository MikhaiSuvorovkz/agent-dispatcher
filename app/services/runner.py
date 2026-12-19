import logging

from app.agents.base import Agent
from app.db import SessionFactory
from app.models import Run, RunStatus, utcnow

logger = logging.getLogger(__name__)


async def execute_run(run_id: str, agent: Agent, session_factory: SessionFactory) -> None:
    """Run the agent for a queued run and store the outcome.

    Called as a background task after the HTTP response is sent, so it opens
    its own database session: the request's session is already closed by then.
    """
    async with session_factory() as session:
        run = await session.get(Run, run_id)
        if run is None:
            logger.warning("Run %s not found, skipping", run_id)
            return

        run.status = RunStatus.RUNNING
        run.started_at = utcnow()
        await session.commit()

        try:
            run.result = await agent.run(run.task, run.model, run.reasoning_effort)
            run.status = RunStatus.DONE
        except Exception as exc:  # Any agent error must end up in the run, not crash the worker.
            logger.exception("Run %s failed", run_id)
            run.status = RunStatus.FAILED
            run.error = f"{type(exc).__name__}: {exc}"

        run.finished_at = utcnow()
        await session.commit()
