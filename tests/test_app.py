"""Tests for the Phase 1 Shpres Flask backend."""

import pytest

from backend.app import create_app
from backend.config import TestingConfig


@pytest.fixture()
def client():
    app = create_app(TestingConfig)
    with app.test_client() as test_client:
        yield test_client


def test_health_check(client):
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.is_json
    assert response.get_json() == {
        "status": "success",
        "project": "Shpres",
        "message": "Backend is running",
    }


def test_not_found_returns_json(client):
    response = client.get("/api/nonexistent")

    assert response.status_code == 404
    assert response.is_json
    payload = response.get_json()
    assert payload["status"] == "error"
    assert payload["error"] == "Not Found"
