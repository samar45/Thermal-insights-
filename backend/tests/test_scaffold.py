from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root() -> None:
    assert client.get("/").status_code == 200


def test_analyze_echoes_profile(s2_agri: Path) -> None:
    with s2_agri.open("rb") as f:
        resp = client.post("/analyze", files=[("files", ("s2_agri.tif", f, "image/tiff"))])
    assert resp.status_code == 200
    body = resp.json()
    profile = body["profile"]
    assert profile["band_count"] == 6
    assert "B04" in profile["band_descriptions"]
    assert profile["crs"] == "EPSG:32643"

    again = client.get(f"/results/{body['id']}")
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]


def test_results_404() -> None:
    assert client.get("/results/nope").status_code == 404
