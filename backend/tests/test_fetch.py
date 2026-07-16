"""Tests for app/fetch.py + the /scenes and /fetch-analyze routes (no network)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import fetch
from app.main import app

FIXTURES = Path(__file__).parent / "fixtures"
client = TestClient(app)


def test_validate_bbox_rejects_bad_boxes():
    with pytest.raises(fetch.FetchError):
        fetch.search_scenes("optical", [1, 2, 3], "2025-01-01", "2025-02-01")
    with pytest.raises(fetch.FetchError):  # inverted
        fetch.search_scenes("optical", [10, 20, 5, 25], "2025-01-01", "2025-02-01")
    with pytest.raises(fetch.FetchError):  # too large
        fetch.search_scenes("optical", [0, 0, 5, 5], "2025-01-01", "2025-02-01")


def test_unknown_product_rejected():
    with pytest.raises(fetch.FetchError):
        fetch.search_scenes("sonar", [0, 0, 0.1, 0.1], "2025-01-01", "2025-02-01")
    resp = client.get("/scenes", params={
        "product": "sonar", "bbox": "0,0,0.1,0.1",
        "start": "2025-01-01", "end": "2025-02-01"})
    assert resp.status_code == 422


def test_scenes_route(monkeypatch):
    def fake_search(product, bbox, start, end, max_cloud=40, limit=12):
        assert product == "thermal" and bbox == [77.0, 28.5, 77.2, 28.7]
        return [{"id": "LC09_TEST", "datetime": "2026-07-12T05:24:00Z",
                 "cloud_cover": 3.9, "platform": "landsat-9",
                 "preview_url": None}]
    monkeypatch.setattr(fetch, "search_scenes", fake_search)
    resp = client.get("/scenes", params={
        "product": "thermal", "bbox": "77.0,28.5,77.2,28.7",
        "start": "2026-01-01", "end": "2026-07-16"})
    assert resp.status_code == 200
    assert resp.json()["scenes"][0]["id"] == "LC09_TEST"


def test_fetch_analyze_route(monkeypatch):
    """fetch_roi is stubbed with a fixture copy; the rest of the pipeline runs."""
    def fake_roi(product, scene_id, bbox, out_path):
        shutil.copy(FIXTURES / "s2_agri.tif", out_path)
        return {"id": scene_id, "datetime": "2025-03-22T05:00:00Z",
                "cloud_cover": 1.0, "platform": "sentinel-2c",
                "preview_url": None, "resolution_m": 10.0,
                "size_px": [64, 64]}
    monkeypatch.setattr(fetch, "fetch_roi", fake_roi)
    resp = client.post("/fetch-analyze", json={
        "product": "optical", "bbox": [75.6, 30.7, 75.72, 30.8],
        "scene_id": "S2_TEST"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["source_scenes"][0]["id"] == "S2_TEST"
    assert any(layer["name"] == "NDVI" for layer in body["layers"])


def test_fetch_analyze_surfaces_fetch_errors(monkeypatch):
    def fake_roi(product, scene_id, bbox, out_path):
        raise fetch.FetchError("scene NOPE not found")
    monkeypatch.setattr(fetch, "fetch_roi", fake_roi)
    resp = client.post("/fetch-analyze", json={
        "product": "optical", "bbox": [75.6, 30.7, 75.72, 30.8],
        "scene_id": "NOPE"})
    assert resp.status_code == 422
    assert "not found" in resp.json()["detail"]
