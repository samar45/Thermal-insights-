from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio

from app import ingest
from app.analyzers import change
from app.insight import rules
from tests import make_fixtures


def _load_pair(a: Path, b: Path, out_dir: Path) -> tuple[np.ndarray, dict]:
    stack, profile = ingest.load(a)
    stack_b, profile_b = ingest.load(b)
    profile["is_pair"] = True
    profile["stack_b"] = stack_b
    profile["profile_b"] = profile_b
    profile["out_dir"] = out_dir
    return stack, profile


def test_harvest_change_detected(s2_agri: Path, s2_agri_later: Path,
                                 tmp_path: Path) -> None:
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    result = change.analyze(stack, profile)

    fi = result["findings_input"]
    # the harvested block is 128x48 px of a 192x192 scene (~17% of valid area)
    assert 10 <= fi["changed_pct"] <= 30
    assert fi["loss_pct"] > fi["gain_pct"]
    assert fi["overlap_pct"] == 100.0

    assert 1 <= len(fi["clusters"]) <= 3
    top = fi["clusters"][0]
    assert top["direction"] == "loss"
    r, c = top["centroid_rowcol"]
    hr, hc = make_fixtures.CROP_TO_HARVEST
    assert hr.start <= r < hr.stop
    assert hc.start <= c < hc.stop
    assert top["area_ha"] > 0

    for layer in result["layers"]:
        assert (tmp_path / layer["png_path"]).exists()
    with rasterio.open(tmp_path / "ndvi_change.tif") as src:
        d = src.read(1)
    # harvested block went veg_high (NDVI .82) -> bare (.16): delta ~ -0.66
    assert np.nanmean(d[hr, hc]) < -0.5


def test_cva_and_transitions(s2_agri: Path, s2_agri_later: Path,
                             tmp_path: Path) -> None:
    """Flood block -> new water; harvest+burn -> vegetation loss; CVA layer."""
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    result = change.analyze(stack, profile)

    names = [layer["name"] for layer in result["layers"]]
    assert "Change magnitude (CVA)" in names
    assert (tmp_path / "change_magnitude.png").exists()
    assert set(result["stats"]["cva_indices"]) == {"NDVI", "MNDWI", "NDBI"}

    fi = result["findings_input"]
    # flood block = 48x24 = 1152 px of ~35700 valid ≈ 3.2%
    assert 2 <= fi["new_water_pct"] <= 5
    assert fi["lost_water_pct"] < 0.5
    # harvest (6144) + burn (2304) turned vegetation into other ≈ 23%
    assert 15 <= fi["veg_loss_pct"] <= 30
    assert fi["veg_gain_pct"] < 3

    from app.insight import rules
    findings = rules.generate({"change": fi}, {"cloud_pct": 0.0})
    assert any("flooded" in f["text"] for f in findings)


def test_partial_overlap_warns(s2_agri: Path, s2_agri_later: Path,
                               tmp_path: Path) -> None:
    """Shift B's footprint 25% east -> overlap 75%, warning finding emitted."""
    shifted = tmp_path / "later_shifted.tif"
    with rasterio.open(s2_agri_later) as src:
        meta = src.meta.copy()
        t = src.transform
        meta["transform"] = rasterio.Affine(t.a, t.b, t.c + 48 * 10,
                                            t.d, t.e, t.f)
        with rasterio.open(shifted, "w", **meta) as dst:
            dst.write(src.read())
            for i in range(src.count):
                dst.set_band_description(i + 1, src.descriptions[i])

    stack, profile = _load_pair(s2_agri, shifted, tmp_path)
    result = change.analyze(stack, profile)
    assert result["findings_input"]["overlap_pct"] == 75.0

    findings = rules.generate({"change": result["findings_input"]},
                              {"cloud_pct": 0.0})
    assert any("overlap" in f["text"] for f in findings)


def test_disjoint_footprints_self_skip(s2_agri: Path, s2_agri_later: Path,
                                       tmp_path: Path) -> None:
    far = tmp_path / "far_away.tif"
    with rasterio.open(s2_agri_later) as src:
        meta = src.meta.copy()
        t = src.transform
        meta["transform"] = rasterio.Affine(t.a, t.b, t.c + 100_000,
                                            t.d, t.e, t.f)
        with rasterio.open(far, "w", **meta) as dst:
            dst.write(src.read())
            for i in range(src.count):
                dst.set_band_description(i + 1, src.descriptions[i])

    stack, profile = _load_pair(s2_agri, far, tmp_path)
    with pytest.raises(ValueError, match="overlap"):
        change.analyze(stack, profile)


def test_pair_via_api(s2_agri: Path, s2_agri_later: Path) -> None:
    from fastapi.testclient import TestClient
    from app.main import app
    client = TestClient(app)
    with s2_agri.open("rb") as fa, s2_agri_later.open("rb") as fb:
        resp = client.post("/analyze", files=[
            ("files", ("before.tif", fa, "image/tiff")),
            ("files", ("after.tif", fb, "image/tiff")),
        ])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["profile"]["is_pair"] is True
    names = [layer["name"] for layer in body["layers"]]
    assert "NDVI change (after − before)" in names
    assert "Changed areas" in names
    assert any("changed" in f["text"] for f in body["findings"])
    assert any("change cluster" in f["text"] for f in body["findings"])
