from fastapi.testclient import TestClient


def test_list_agents_includes_echo(client: TestClient) -> None:
    response = client.get("/agents")

    assert response.status_code == 200
    names = [agent["name"] for agent in response.json()]
    assert "echo" in names
