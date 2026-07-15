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


def test_phase2_acceptance_ndvi_stats_finding(s2_agri: Path) -> None:
    """Agri fixture -> NDVI layer + stats + at least one templated finding."""
    body = _analyze(s2_agri, lens="agriculture")
    ndvi = next(l for l in body["layers"] if l["name"] == "NDVI")
    assert ndvi["stats"]["valid_pixel_pct"] > 50
    assert -1 <= ndvi["stats"]["mean"] <= 1
    png = RESULTS_DIR / body["id"] / Path(ndvi["png_path"]).name
    assert png.exists()

    assert len(body["findings"]) >= 1
    assert any("vegetation" in f["text"].lower() for f in body["findings"])
    for f in body["findings"]:
        assert f["severity"] in ("info", "notable", "alert")
        assert f["numbers"], "findings must carry their numbers"


def test_phase5_report_offline(s2_agri: Path, monkeypatch) -> None:
    """Acceptance: full report generates via the offline fallback path."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    body = _analyze(s2_agri, lens="environment")
    assert body["narration_source"] == "template"
    md = body["report_markdown"]
    assert md.startswith("# Satellite image analysis report")
    assert "## Findings" in md
    assert "## Analyses performed" in md
    # report.md is exported alongside the artifacts
    assert (RESULTS_DIR / body["id"] / "report.md").exists()


def test_analyze_plain_jpg(tmp_path: Path) -> None:
    """A normal photo still gets a true-colour layer; spectral analyzers skip."""
    import numpy as np
    from PIL import Image
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)
    path = tmp_path / "photo.jpg"
    Image.fromarray(img, "RGB").save(path)

    body = _analyze(path)
    assert body["profile"]["bands"] == {"red": 0, "green": 1, "blue": 2}
    assert body["profile"]["has_geo"] is False
    names = [layer["name"] for layer in body["layers"]]
    assert "True colour" in names


def test_sample_analysis() -> None:
    resp = client.get("/samples")
    assert resp.status_code == 200
    assert "s2_agri.tif" in resp.json()["samples"]

    resp = client.post("/analyze", data={"sample": "s2_agri.tif"})
    assert resp.status_code == 200
    assert any(l["name"] == "NDVI" for l in resp.json()["layers"])

    assert client.post("/analyze", data={"sample": "../evil.tif"}).status_code == 404
    assert client.post("/analyze", data={}).status_code == 422


def test_results_roundtrip(s2_agri: Path) -> None:
    body = _analyze(s2_agri)
    again = client.get(f"/results/{body['id']}")
    assert again.status_code == 200
    assert again.json()["id"] == body["id"]
