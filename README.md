# Agent Dispatcher

[![CI](https://github.com/MikhaiSuvorovkz/agent-dispatcher/actions/workflows/ci.yml/badge.svg)](https://github.com/MikhaiSuvorovkz/agent-dispatcher/actions/workflows/ci.yml)

A small HTTP service that dispatches tasks to AI agents. A client submits a task,
picks an agent, a model and a reasoning effort; the service creates a **run**,
executes it in the background and exposes its status and result.

Agents plug in through one shared interface, so adding a new agent means writing
one class. Two agents are included:

- `echo` needs no API keys or network access, so the project runs as soon as it is cloned;
- `openrouter` sends the task to any model on [OpenRouter](https://openrouter.ai).
  It is enabled only when `OPENROUTER_API_KEY` is set.

An [MCP](https://modelcontextprotocol.io) server on top of the same API lets an AI model
(Claude Desktop, Claude Code, any MCP client) create runs and read their status itself.

## Stack

Python 3.14 · FastAPI · Pydantic · SQLAlchemy 2 (async) + SQLite · httpx2 · MCP Python SDK · pytest · ruff · uv · Docker · GitHub Actions

## Architecture

```
Client ──HTTP──▶ FastAPI routers ──▶ SQLite (runs table)
                      │
                      └─ BackgroundTasks ──▶ runner ──▶ Agent (echo | openrouter ──HTTP──▶ OpenRouter)
                                               │
                                               └──▶ SQLite (run_logs table)

AI model ──MCP (stdio)──▶ app/mcp_server.py ──HTTP──▶ the same API
```

`POST /runs` stores the run as `queued` and returns immediately. After the response
is sent, a background task moves it to `running`, calls the agent, and saves the
outcome as `done` (with `result`) or `failed` (with `error`). Each step is written
to the run's log.

```
app/
├── main.py          # application factory (create_app), startup/shutdown
├── config.py        # settings from environment / .env
├── mcp_server.py    # MCP server: API endpoints as tools for AI models
├── db.py            # SQLAlchemy base and session dependencies
├── models.py        # Run and RunLog ORM models, enums
├── schemas.py       # request/response models
├── api/             # routers: /runs, /agents, /health
├── services/        # background run execution
└── agents/          # Agent interface, registry, echo and OpenRouter agents
tests/               # API tests, each on a fresh SQLite file
```

## Running locally

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
uv sync                                   # create .venv and install dependencies
cp .env.example .env                      # optional: override settings
uv run uvicorn app.main:create_app --factory --reload   # start on http://127.0.0.1:8000
```

Interactive API docs: http://127.0.0.1:8000/docs

To enable the OpenRouter agent, put your key in `.env`:

```bash
OPENROUTER_API_KEY=sk-or-...
```

Run the tests (no network or key needed, HTTP calls are mocked; MCP tests go through the real API in-process):

```bash
uv run pytest
uv run ruff check                         # lint (rules are in pyproject.toml)
```

GitHub Actions runs both on every push and pull request (`.github/workflows/ci.yml`).

## Running with Docker

```bash
cp .env.example .env      # optional: add OPENROUTER_API_KEY
docker compose up --build
```

The API is on http://localhost:8000. The SQLite database is kept in the `data` volume.
The image has a `HEALTHCHECK` on `/health`, so `docker compose ps` shows whether the service is healthy.

## MCP server

`app/mcp_server.py` is a thin adapter: each MCP tool is one call to the REST API, so the
API stays the single source of truth. It talks to the client over stdio.

| Tool           | What it does                                                    |
|----------------|-----------------------------------------------------------------|
| `list_agents`  | Available agents                                                |
| `create_run`   | Start a run (`task`, `agent`, `model`, `reasoning_effort`)      |
| `get_run`      | Status, result or error; `wait_seconds` waits for the run to finish |
| `list_runs`    | Recent runs                                                     |
| `get_run_logs` | Log lines of a run                                              |

API errors (unknown agent, unknown run, API not running) come back to the model as tool errors
with a readable message.

Start the API first (locally or with Docker), then connect a client.

**Claude Code:**

```bash
claude mcp add agent-dispatcher -e DISPATCHER_URL=http://127.0.0.1:8000 -- uv --directory /absolute/path/to/agent-dispatcher run python -m app.mcp_server
```

**Claude Desktop** (`claude_desktop_config.json`) or any other MCP client:

```json
{
  "mcpServers": {
    "agent-dispatcher": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/agent-dispatcher", "run", "python", "-m", "app.mcp_server"],
      "env": { "DISPATCHER_URL": "http://127.0.0.1:8000" }
    }
  }
}
```

Then ask the model something like: *"Use the echo agent to run the task 'hello' and show me the result."*

## API

| Method | Path          | Description                                  |
|--------|---------------|----------------------------------------------|
| POST   | `/runs`       | Create a run and execute it in the background |
| GET    | `/runs`       | List runs, newest first (`?limit=`, max 200)  |
| GET    | `/runs/{id}`  | Run status, result or error, timestamps       |
| GET    | `/runs/{id}/logs` | Log lines of a run, oldest first          |
| GET    | `/agents`     | Available agents                              |
| GET    | `/health`     | Liveness check, also pings the database (`503` if it is down) |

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

```bash
curl -s http://127.0.0.1:8000/runs/<id>/logs
```

With the OpenRouter agent, `model` is an OpenRouter model id (`provider/model`, see https://openrouter.ai/models):

```bash
curl -s -X POST http://127.0.0.1:8000/runs \
  -H "Content-Type: application/json" \
  -d '{"task": "Explain recursion in one sentence", "agent": "openrouter", "model": "deepseek/deepseek-v4.1-flash", "reasoning_effort": "low"}'
```

An unknown agent name returns `422` before any run is created; an unknown run id returns `404`.

## Errors and timeouts

- An agent reports expected failures by raising `AgentError`; its message becomes the run's `error`.
- The OpenRouter agent turns timeouts, network errors, HTTP errors and malformed
  responses into short `AgentError` messages, e.g. `OpenRouter returned HTTP 401: ...`.
  The API key never appears in errors or logs.
- Every run has a hard limit (`RUN_TIMEOUT_SECONDS`, default 120). A run that exceeds it
  is marked `failed` with `Run timed out after ... s`.
- Any other exception is treated as a bug: it is logged on the server with a traceback, and
  the run is marked `failed` with only the exception type (`Unexpected error: RuntimeError`),
  because the exception text may contain data that must not reach the client.

## Configuration

| Variable                     | Default                                   | Description                         |
|------------------------------|-------------------------------------------|-------------------------------------|
| `DATABASE_URL`               | `sqlite+aiosqlite:///./agent_dispatcher.db` | SQLAlchemy async database URL     |
| `RUN_TIMEOUT_SECONDS`        | `120`                                     | Hard limit for a whole run          |
| `OPENROUTER_API_KEY`         | empty                                     | Enables the `openrouter` agent      |
| `OPENROUTER_TIMEOUT_SECONDS` | `60`                                      | Timeout of one OpenRouter request   |
| `DISPATCHER_URL`             | `http://127.0.0.1:8000`                   | API address used by the MCP server  |

## Adding an agent

```python
from app.agents.base import Agent, LogFn
from app.models import ReasoningEffort


class UppercaseAgent(Agent):
    name = "uppercase"
    description = "Returns the task in upper case."

    async def run(self, task: str, model: str, reasoning_effort: ReasoningEffort, log: LogFn) -> str:
        await log("Converting to upper case")
        return task.upper()
```

Then register it in `build_default_registry()` in `app/agents/registry.py`.
Raise `AgentError` for expected failures.

## Design notes and limitations

- **Background execution uses FastAPI `BackgroundTasks`** — in-process, no queue or broker.
  This keeps the project small, but a run dies with the process. On startup the service
  marks runs left `queued` or `running` as `failed` ("Interrupted: the service restarted ..."),
  so no run hangs forever. This assumes a single API process; a production version would
  use a durable job queue instead.
- **Tables are created on startup** with `create_all`; a real project would use Alembic migrations.
- **The background task opens its own database session**, because the request's
  session is closed once the response is sent.
- All timestamps are stored and returned in UTC.
- **The OpenRouter agent opens an HTTP client per run.** Simple and enough for this load;
  a shared client with connection pooling would be the next step under real traffic.

## License

[MIT](LICENSE)
