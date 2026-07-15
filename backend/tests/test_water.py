from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from app import ingest
from app.analyzers import water
from tests.make_fixtures import WATER


def _write_tif(path: Path, bands: dict[str, np.ndarray]) -> None:
    names = list(bands)
    first = bands[names[0]]
    with rasterio.open(
        path, "w", driver="GTiff", height=first.shape[0], width=first.shape[1],
        count=len(names), dtype="uint16", crs="EPSG:32643", nodata=0,
        transform=from_origin(500000, 2000000, 10.0, 10.0),
    ) as dst:
        for i, name in enumerate(names, start=1):
            dst.write(bands[name].astype(np.uint16), i)
            dst.set_band_description(i, name)


def test_maps_lake_on_agri_scene(s2_agri: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(s2_agri)
    profile["out_dir"] = tmp_path
    result = water.analyze(stack, profile)

    stats = result["stats"]
    assert stats["index_used"] == "MNDWI"
    assert 4 <= stats["water_pct"] <= 9
    assert stats["n_water_bodies"] == 1

    r, c = stats["largest_body_rowcol"]
    rows, cols = WATER
    assert rows.start <= r < rows.stop
    assert cols.start <= c < cols.stop
    assert "largest_body_ha" in stats

    layer = result["layers"][0]
    assert (tmp_path / layer["png_path"]).exists()
    assert (tmp_path / layer["geotiff_path"]).exists()
    assert layer["geotiff_path"] == "water_index.tif"

    # findings_input mirrors stats minus valid_pixel_pct
    assert "valid_pixel_pct" not in result["findings_input"]
    assert result["findings_input"]["water_pct"] == stats["water_pct"]


def test_no_water_scene_reports_zero(tmp_path: Path) -> None:
    """Dry bare-soil scene: Otsu still splits the histogram, sanity guard wins."""
    rng = np.random.default_rng(1)
    size = 64
    b03 = np.clip(rng.normal(1100, 30, (size, size)), 1, 10000)
    b11 = np.clip(rng.normal(2600, 30, (size, size)), 1, 10000)
    path = tmp_path / "dry.tif"
    _write_tif(path, {"B03": b03, "B11": b11})

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    result = water.analyze(stack, profile)

    assert result["stats"]["index_used"] == "MNDWI"
    assert result["stats"]["water_pct"] == 0.0
    assert result["stats"]["n_water_bodies"] == 0
    assert "otsu_threshold" in result["stats"]


def test_ndwi_fallback_when_no_swir(tmp_path: Path) -> None:
    """Only green + nir -> NDWI, and a positive-NDWI patch is detected."""
    rng = np.random.default_rng(2)
    size = 64
    b03 = np.clip(rng.normal(700, 20, (size, size)), 1, 10000)   # land green
    b08 = np.clip(rng.normal(2400, 40, (size, size)), 1, 10000)  # land nir
    # water patch: high green, very low nir -> positive NDWI
    b03[0:16, 0:16] = np.clip(rng.normal(900, 20, (16, 16)), 1, 10000)
    b08[0:16, 0:16] = np.clip(rng.normal(200, 20, (16, 16)), 1, 10000)
    path = tmp_path / "ndwi.tif"
    _write_tif(path, {"B03": b03, "B08": b08})

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    result = water.analyze(stack, profile)

    assert result["stats"]["index_used"] == "NDWI"
    assert result["stats"]["water_pct"] > 0.0
    assert result["stats"]["n_water_bodies"] == 1


def test_only_green_raises(tmp_path: Path) -> None:
    rng = np.random.default_rng(3)
    size = 64
    b03 = np.clip(rng.normal(700, 20, (size, size)), 1, 10000)
    path = tmp_path / "green_only.tif"
    _write_tif(path, {"B03": b03})

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    with pytest.raises(ValueError):
        water.analyze(stack, profile)
