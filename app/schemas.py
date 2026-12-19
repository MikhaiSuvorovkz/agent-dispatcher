from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import LogLevel, ReasoningEffort, RunStatus


class RunCreate(BaseModel):
    """Request body for POST /runs."""

    task: str = Field(min_length=1, max_length=20_000, examples=["Summarize this text"])
    agent: str = Field(min_length=1, examples=["echo"])
    model: str = Field(min_length=1, max_length=128, examples=["any-model"])
    reasoning_effort: ReasoningEffort = ReasoningEffort.MEDIUM


class RunRead(BaseModel):
    """A run as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    task: str
    agent: str
    model: str
    reasoning_effort: ReasoningEffort
    status: RunStatus
    result: str | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class AgentRead(BaseModel):
    name: str
    description: str


class RunLogRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    created_at: datetime
    level: LogLevel
    message: str
