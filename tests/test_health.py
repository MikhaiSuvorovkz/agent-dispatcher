from fastapi.testclient import TestClient

from app.db import get_session


def test_health_reports_ok(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


def test_health_reports_unavailable_database(client: TestClient) -> None:
    class BrokenSession:
        async def execute(self, *args: object, **kwargs: object) -> None:
            raise OSError("database is gone")

    async def broken_session() -> BrokenSession:
        return BrokenSession()

    client.app.dependency_overrides[get_session] = broken_session
    response = client.get("/health")

    assert response.status_code == 503
    assert response.json()["status"] == "error"
