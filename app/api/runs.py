from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import select

from app.agents.registry import RegistryDep
from app.db import SessionDep, SessionFactoryDep
from app.models import Run
from app.schemas import RunCreate, RunRead
from app.services.runner import execute_run

router = APIRouter(prefix="/runs", tags=["runs"])


@router.post("", response_model=RunRead, status_code=status.HTTP_202_ACCEPTED)
async def create_run(
    payload: RunCreate,
    background_tasks: BackgroundTasks,
    session: SessionDep,
    session_factory: SessionFactoryDep,
    registry: RegistryDep,
) -> Run:
    """Create a run in the `queued` state and execute it in the background."""
    agent = registry.get(payload.agent)
    if agent is None:
        available = ", ".join(a.name for a in registry.all())
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Unknown agent '{payload.agent}'. Available agents: {available}",
        )

    run = Run(**payload.model_dump())
    session.add(run)
    await session.commit()

    background_tasks.add_task(execute_run, run.id, agent, session_factory)
    return run


@router.get("", response_model=list[RunRead])
async def list_runs(
    session: SessionDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Run]:
    """List runs, newest first."""
    result = await session.scalars(select(Run).order_by(Run.created_at.desc()).limit(limit))
    return list(result)


@router.get("/{run_id}", response_model=RunRead)
async def get_run(run_id: str, session: SessionDep) -> Run:
    run = await session.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return run
