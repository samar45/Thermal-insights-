from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio

from app import ingest
from app.analyzers import indices
from tests import make_fixtures

NAN = np.nan


def test_ndvi_hand_computed_5x5() -> None:
    """NDVI verified against hand-computed values, incl. zero denom + nodata."""
    red = np.array([
        [100, 200, 300, 400, 500],
        [100, 100, 100, 100, 100],
        [0,   0,   250, 250, 750],
        [500, 400, 300, 200, 100],
        [100, 100, 100, 100, 100],
    ], dtype=np.float32)
    nir = np.array([
        [300, 200, 100, 400, 1500],
        [900, 400, 100, 300, 700],
        [0,   100, 750, 250, 250],
        [500, 800, 900, 600, 900],
        [NAN, 300, 100, 700, 900],
    ], dtype=np.float32)

    expected = np.array([
        # (nir - red) / (nir + red), worked out by hand
        [0.5,  0.0, -0.5, 0.0,  0.5],
        [0.8,  0.6,  0.0, 0.5,  0.75],
        [NAN,  1.0,  0.5, 0.0, -0.5],   # 0/0 -> NaN
        [0.0,  1/3,  0.5, 0.5,  0.8],
        [NAN,  0.5,  0.0, 0.75, 0.8],   # nodata NaN propagates
    ], dtype=np.float32)

    np.testing.assert_allclose(indices.ndvi(nir, red), expected,
                               rtol=1e-6, equal_nan=True)


def test_other_index_formulas() -> None:
    g = np.array([[600.0]], dtype=np.float32)
    n = np.array([[200.0]], dtype=np.float32)
    s16 = np.array([[100.0]], dtype=np.float32)
    s22 = np.array([[600.0]], dtype=np.float32)
    np.testing.assert_allclose(indices.ndwi(g, n), [[0.5]])
    np.testing.assert_allclose(indices.mndwi(g, s16), [[5 / 7]])
    np.testing.assert_allclose(indices.ndbi(s16, n), [[-1 / 3]])
    np.testing.assert_allclose(indices.nbr(n, s22), [[-0.5]])


def test_evi_dn_scaling() -> None:
    """EVI on DN-scaled (0-10000) inputs must match the 0-1 reflectance result."""
    nir = np.full((3, 3), 4000.0, dtype=np.float32)
    red = np.full((3, 3), 400.0, dtype=np.float32)
    blue = np.full((3, 3), 300.0, dtype=np.float32)
    # reflectance: 2.5*(0.4-0.04)/(0.4+6*0.04-7.5*0.03+1) = 0.9/1.415
    np.testing.assert_allclose(indices.evi(nir, red, blue),
                               np.full((3, 3), 0.9 / 1.415), rtol=1e-5)


def test_analyze_on_agri_fixture(s2_agri: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(s2_agri)
    profile["out_dir"] = tmp_path
    result = indices.analyze(stack, profile)

    names = [layer["name"] for layer in result["layers"]]
    # focused POC: vegetation + one water index (MNDWI wins over NDWI here)
    assert set(names) == {"NDVI", "MNDWI"}
    for layer in result["layers"]:
        assert (tmp_path / layer["png_path"]).exists()
        assert (tmp_path / layer["geotiff_path"]).exists()

    # healthy crops (NDVI ~0.82) cover about a third of the synthetic scene
    fi = result["findings_input"]
    assert fi["dense_veg_pct"] > 20
    assert fi["water_pct"] > 3          # the lake
    assert 0 < fi["ndvi_mean"] < 1

    # cloud region must be NaN in the written NDVI GeoTIFF
    with rasterio.open(tmp_path / "ndvi.tif") as src:
        nd = src.read(1)
    r, c = make_fixtures.CLOUD
    assert np.isnan(nd[r, c]).all()
    # water NDVI strongly negative: (200-400)/(200+400) = -1/3
    w_r, w_c = make_fixtures.WATER
    assert np.nanmean(nd[w_r, w_c]) < -0.2
    # healthy crop NDVI ~ (4000-400)/(4000+400) = 0.818
    h_r, h_c = make_fixtures.CROP_HEALTHY
    np.testing.assert_allclose(np.nanmean(nd[h_r, h_c]), 0.818, atol=0.02)
