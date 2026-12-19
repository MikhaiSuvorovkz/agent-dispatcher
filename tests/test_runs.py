from fastapi.testclient import TestClient


def create_run(client: TestClient, **overrides: str) -> dict:
    payload = {"task": "Hello", "agent": "echo", "model": "test-model", "reasoning_effort": "low"}
    payload.update(overrides)
    response = client.post("/runs", json=payload)
    assert response.status_code == 202, response.text
    return response.json()


def test_create_run_returns_queued_run(client: TestClient) -> None:
    run = create_run(client)

    assert run["status"] == "queued"
    assert run["task"] == "Hello"
    assert run["agent"] == "echo"
    assert run["model"] == "test-model"
    assert run["reasoning_effort"] == "low"
    assert run["started_at"] is None


def test_run_is_executed_in_background(client: TestClient) -> None:
    # TestClient runs background tasks before returning the response,
    # so the run is already finished when we read it back.
    run_id = create_run(client)["id"]

    run = client.get(f"/runs/{run_id}").json()

    assert run["status"] == "done"
    assert "Hello" in run["result"]
    assert run["error"] is None
    assert run["started_at"] is not None
    assert run["finished_at"] >= run["started_at"]


def test_agent_error_marks_run_as_failed(client: TestClient) -> None:
    run_id = create_run(client, agent="failing")["id"]

    run = client.get(f"/runs/{run_id}").json()

    assert run["status"] == "failed"
    assert run["result"] is None
    assert run["error"] == "upstream service is unavailable"
    assert run["finished_at"] is not None


def test_unexpected_exception_marks_run_as_failed(client: TestClient) -> None:
    run_id = create_run(client, agent="crashing")["id"]

    run = client.get(f"/runs/{run_id}").json()

    assert run["status"] == "failed"
    assert run["error"] == "Unexpected error: RuntimeError: something went wrong"


def test_run_timeout_marks_run_as_failed(client: TestClient) -> None:
    run_id = create_run(client, agent="slow")["id"]

    run = client.get(f"/runs/{run_id}").json()

    assert run["status"] == "failed"
    assert "timed out" in run["error"]


def test_logs_of_successful_run(client: TestClient) -> None:
    run_id = create_run(client)["id"]

    logs = client.get(f"/runs/{run_id}/logs").json()

    messages = [line["message"] for line in logs]
    assert messages[0].startswith("Run started: agent=echo")
    assert messages[-1].startswith("Run finished")
    assert all(line["level"] == "info" for line in logs)


def test_logs_of_failed_run_end_with_error(client: TestClient) -> None:
    run_id = create_run(client, agent="failing")["id"]

    logs = client.get(f"/runs/{run_id}/logs").json()

    assert logs[-1]["level"] == "error"
    assert logs[-1]["message"] == "upstream service is unavailable"


def test_logs_of_unknown_run_return_404(client: TestClient) -> None:
    assert client.get("/runs/does-not-exist/logs").status_code == 404


def test_reasoning_effort_defaults_to_medium(client: TestClient) -> None:
    response = client.post("/runs", json={"task": "Hi", "agent": "echo", "model": "m"})

    assert response.status_code == 202
    assert response.json()["reasoning_effort"] == "medium"


def test_unknown_agent_is_rejected(client: TestClient) -> None:
    response = client.post("/runs", json={"task": "Hi", "agent": "nope", "model": "m"})

    assert response.status_code == 422
    assert "nope" in response.json()["detail"]
    assert client.get("/runs").json() == []


def test_invalid_payload_is_rejected(client: TestClient) -> None:
    response = client.post(
        "/runs",
        json={"task": "", "agent": "echo", "model": "m", "reasoning_effort": "extreme"},
    )

    assert response.status_code == 422


def test_get_unknown_run_returns_404(client: TestClient) -> None:
    response = client.get("/runs/does-not-exist")

    assert response.status_code == 404


def test_list_runs_returns_newest_first(client: TestClient) -> None:
    first = create_run(client, task="first")
    second = create_run(client, task="second")

    runs = client.get("/runs").json()

    assert [run["id"] for run in runs] == [second["id"], first["id"]]


def test_list_runs_respects_limit(client: TestClient) -> None:
    for i in range(3):
        create_run(client, task=f"task {i}")

    assert len(client.get("/runs", params={"limit": 2}).json()) == 2
