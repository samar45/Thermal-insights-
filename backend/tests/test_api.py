from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import RESULTS_DIR, app

client = TestClient(app)


def _analyze(path: Path, **form: str) -> dict:
    with path.open("rb") as f:
        resp = client.post("/analyze",
                           files=[("files", (path.name, f, "image/tiff"))],
                           data=form)
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_analyze_returns_profile_and_true_color(s2_agri: Path) -> None:
    body = _analyze(s2_agri)
    profile = body["profile"]
    assert profile["bands"]["red"] == 2
    assert profile["bands"]["nir"] == 3
    assert profile["resolution_m"] == 10.0
    assert profile["unresolved"] == []

    names = [layer["name"] for layer in body["layers"]]
    assert "True colour" in names
    tc = next(l for l in body["layers"] if l["name"] == "True colour")
    png = RESULTS_DIR / body["id"] / Path(tc["png_path"]).name
    assert png.exists() and png.stat().st_size > 0

    # skips are surfaced, never silent
    assert all("skipped_because" in s for s in body["skips"])


def test_results_roundtrip(s2_agri: Path) -> None:
    body = _analyze(s2_agri)
    again = client.get(f"/results/{body['id']}")
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]
