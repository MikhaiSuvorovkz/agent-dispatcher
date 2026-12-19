from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.agents import AgentRegistry, build_default_registry
from app.api import agents, health, runs
from app.config import Settings
from app.db import Base
from app.services.runner import fail_interrupted_runs


def create_app(
    settings: Settings | None = None,
    registry: AgentRegistry | None = None,
) -> FastAPI:
    """Build the application.

    Uvicorn calls this as a factory (`uvicorn app.main:create_app --factory`),
    so importing this module has no side effects. Tests call it with their own
    settings and agents.
    """
    settings = settings or Settings()
    engine = create_async_engine(settings.database_url)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Create tables on startup. A real project would use migrations (Alembic).
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        await fail_interrupted_runs(session_factory)
        yield
        await engine.dispose()

    app = FastAPI(title="Agent Dispatcher", version="0.1.0", lifespan=lifespan)
    app.state.session_factory = session_factory
    app.state.settings = settings
    app.state.agents = registry if registry is not None else build_default_registry(settings)

    app.include_router(runs.router)
    app.include_router(agents.router)
    app.include_router(health.router)
    return app
