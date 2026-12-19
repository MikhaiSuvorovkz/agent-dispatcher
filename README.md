# Agent Dispatcher

A small HTTP service that dispatches tasks to AI agents. A client submits a task,
picks an agent, a model and a reasoning effort; the service creates a **run**,
executes it in the background and exposes its status and result.

Agents plug in through one shared interface, so adding a new agent means writing
one class. The built-in `echo` agent needs no API keys or network access, so the
project runs as soon as it is cloned.

## Stack

Python 3.14 · FastAPI · Pydantic · SQLAlchemy 2 (async) + SQLite · pytest · uv

## Architecture

```
Client ──HTTP──▶ FastAPI routers ──▶ SQLite (runs table)
                      │
                      └─ BackgroundTasks ──▶ runner ──▶ AgentRegistry ──▶ Agent (echo, ...)
```

`POST /runs` stores the run as `queued` and returns immediately. After the response
is sent, a background task moves it to `running`, calls the agent, and saves the
outcome as `done` (with `result`) or `failed` (with `error`).

```
app/
├── main.py          # application factory, startup/shutdown
├── config.py        # settings from environment / .env
├── db.py            # SQLAlchemy base and session dependencies
├── models.py        # Run ORM model and enums
├── schemas.py       # request/response models
├── api/             # routers: /runs, /agents
├── services/        # background run execution
└── agents/          # Agent interface, registry, echo agent
tests/               # API tests, each on a fresh SQLite file
```

## Running locally

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync                                   # create .venv and install dependencies
cp .env.example .env                      # optional: override settings
uv run uvicorn app.main:app --reload      # start on http://127.0.0.1:8000
```

Interactive API docs: http://127.0.0.1:8000/docs

Run the tests:

```bash
uv run pytest
```

## API

| Method | Path          | Description                                  |
|--------|---------------|----------------------------------------------|
| POST   | `/runs`       | Create a run and execute it in the background |
| GET    | `/runs`       | List runs, newest first (`?limit=`, max 200)  |
| GET    | `/runs/{id}`  | Run status, result or error, timestamps       |
| GET    | `/agents`     | Available agents                              |

Run statuses: `queued` → `running` → `done` | `failed`.

### Example

```bash
curl -s -X POST http://127.0.0.1:8000/runs \
  -H "Content-Type: application/json" \
  -d '{"task": "Say hello", "agent": "echo", "model": "any-model", "reasoning_effort": "low"}'
```

```json
{
  "id": "6f1c...",
  "task": "Say hello",
  "agent": "echo",
  "model": "any-model",
  "reasoning_effort": "low",
  "status": "queued",
  "result": null,
  "error": null,
  "created_at": "2026-12-19T10:00:00Z",
  "started_at": null,
  "finished_at": null
}
```

```bash
curl -s http://127.0.0.1:8000/runs/<id>
```

An unknown agent name returns `422` before any run is created; an unknown run id returns `404`.

## Adding an agent

```python
from app.agents.base import Agent
from app.models import ReasoningEffort


class UppercaseAgent(Agent):
    name = "uppercase"
    description = "Returns the task in upper case."

    async def run(self, task: str, model: str, reasoning_effort: ReasoningEffort) -> str:
        return task.upper()
```

Then register it in `build_default_registry()` in `app/agents/registry.py`.

## Design notes and limitations

- **Background execution uses FastAPI `BackgroundTasks`** — in-process, no queue or broker.
  This keeps the project small, but a run that is in progress when the process
  stops stays in `running`. A production version would use a durable job queue.
- **Tables are created on startup** with `create_all`; a real project would use Alembic migrations.
- **The background task opens its own database session**, because the request's
  session is closed once the response is sent.
- All timestamps are stored and returned in UTC.
