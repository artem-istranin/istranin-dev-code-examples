import pytest
from fastapi.testclient import TestClient

from changelog.config import Settings
from changelog.main import create_app


@pytest.fixture
def client(tmp_path) -> TestClient:
    app = create_app(Settings(db_path=str(tmp_path / "test.db")))
    return TestClient(app)


@pytest.fixture
def draft(client) -> dict:
    response = client.post(
        "/entries",
        json={
            "version": "1.4.0",
            "title": "Dark mode",
            "body": "Finally.",
        },
    )
    return response.json()
