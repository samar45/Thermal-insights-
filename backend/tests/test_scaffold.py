from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root() -> None:
    assert client.get("/").status_code == 200


def test_results_404() -> None:
    assert client.get("/results/nope").status_code == 404
