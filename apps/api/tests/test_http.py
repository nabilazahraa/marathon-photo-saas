"""Routing-level errors use the problem format. No database is needed: the lifespan is not run."""

import pytest
from fastapi.testclient import TestClient

from marathon_api.main import create_app
from marathon_api.settings import Settings


@pytest.fixture
def bare_client():
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment="test",
        app_dsn="postgresql://unit_app:x@127.0.0.1:1/none",
        identity_dsn="postgresql://unit_identity:x@127.0.0.1:1/none",
        locator_keys={"local": "u" * 48},
    )
    return TestClient(create_app(settings), base_url="https://testserver")


def test_unknown_path_is_problem_json(bare_client):
    response = bare_client.get("/v1/does-not-exist?email=runner@example.invalid")
    assert response.status_code == 404
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == "resource_not_found"
    assert set(body) == {"status", "title", "code", "requestId"}
    assert body["requestId"] == response.headers["X-Request-ID"]
    assert "example.invalid" not in response.text


def test_wrong_method_is_problem_json_with_allow(bare_client):
    response = bare_client.delete("/health/live")
    assert response.status_code == 405
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["code"] == "method_not_allowed"
    assert response.headers["Allow"] == "GET"
    assert response.headers["Cache-Control"] == "no-store"
