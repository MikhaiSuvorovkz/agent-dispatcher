import logging

from fastapi import APIRouter, Response, status
from sqlalchemy import text

from app.db import SessionDep

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health(session: SessionDep, response: Response) -> dict[str, str]:
    """Liveness check that also verifies the database answers."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception:
        logger.exception("Health check: database is not available")
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "error", "database": "unavailable"}
    return {"status": "ok", "database": "ok"}
