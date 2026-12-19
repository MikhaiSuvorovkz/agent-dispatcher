from fastapi import APIRouter

from app.agents.registry import RegistryDep
from app.schemas import AgentRead

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("", response_model=list[AgentRead])
async def list_agents(registry: RegistryDep) -> list[AgentRead]:
    return [AgentRead(name=a.name, description=a.description) for a in registry.all()]
