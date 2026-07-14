from __future__ import annotations

from pathlib import Path

import numpy as np

from app import ingest
from tests import make_fixtures


def test_s2_bands_identified_from_descriptions(s2_agri: Path) -> None:
    stack, profile = ingest.load(s2_agri)
    assert profile["bands"] == {
        "blue": 0, "green": 1, "red": 2, "nir": 3, "swir16": 4, "swir22": 5,
        "scl": 6,
    }
    assert profile["unresolved"] == []
    assert profile["resolution_m"] == 10.0
    assert profile["crs"] == "EPSG:32643"
    assert profile["has_geo"] is True
    assert stack.dtype == np.float32


def test_nodata_becomes_nan(s2_agri: Path) -> None:
    stack, _ = ingest.load(s2_agri)
    corner = stack[:, make_fixtures.NODATA_CORNER[0], make_fixtures.NODATA_CORNER[1]]
    assert np.isnan(corner).all()


def test_cloud_mask_from_scl(s2_agri: Path) -> None:
    _, profile = ingest.load(s2_agri)
    mask = profile["cloud_mask"]
    assert mask is not None
    r, c = make_fixtures.CLOUD
    assert mask[r, c].all()
    # nodata corner is SCL 0, not a cloud class
    assert not mask[make_fixtures.NODATA_CORNER].any()


def test_landsat_names(landsat_thermal: Path) -> None:
    _, profile = ingest.load(landsat_thermal)
    assert profile["bands"] == {"red": 0, "nir": 1, "thermal": 2}
    assert profile["resolution_m"] == 30.0


def test_unresolved_and_manual_band_map(tmp_path: Path) -> None:
    """A file with no descriptions must NOT be guessed; band_map resolves it."""
    path = tmp_path / "mystery.tif"
    arr = np.full((8, 8), 100, dtype=np.uint16)
    bands = {"": arr, " ": arr + 1}
    # write without descriptions
    import rasterio
    from rasterio.transform import from_origin
    with rasterio.open(path, "w", driver="GTiff", height=8, width=8, count=2,
                       dtype="uint16", crs="EPSG:32643",
                       transform=from_origin(0, 0, 10, 10), nodata=0) as dst:
        dst.write(arr, 1)
        dst.write(arr + 1, 2)

    _, profile = ingest.load(path)
    assert profile["bands"] == {}
    assert profile["unresolved"] == ["band_1?", "band_2?"]

    _, profile2 = ingest.load(path, band_map={"red": 0, "nir": 1})
    assert profile2["bands"] == {"red": 0, "nir": 1}
    assert profile2["unresolved"] == []


def test_plain_rgb_png(tmp_path: Path) -> None:
    """Ordinary photos: RGB identified from colour interpretation, no geo."""
    from PIL import Image
    rng = np.random.default_rng(0)
    img = rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)
    path = tmp_path / "photo.png"
    Image.fromarray(img, "RGB").save(path)

    stack, profile = ingest.load(path)
    assert profile["bands"] == {"red": 0, "green": 1, "blue": 2}
    assert profile["has_geo"] is False
    assert profile["resolution_m"] is None
    assert profile["bounds"] is None
    assert profile["unresolved"] == []
    assert stack.dtype == np.float32


def test_rgba_png_alpha_is_nodata(tmp_path: Path) -> None:
    from PIL import Image
    img = np.full((32, 32, 4), 200, dtype=np.uint8)
    img[:8, :8, 3] = 0  # transparent corner
    path = tmp_path / "photo_rgba.png"
    Image.fromarray(img, "RGBA").save(path)

    stack, profile = ingest.load(path)
    assert {"red", "green", "blue", "alpha"} <= profile["bands"].keys()
    assert np.isnan(stack[0, :8, :8]).all()
    assert np.isfinite(stack[0, 16:, 16:]).all()


def test_grayscale_jpg(tmp_path: Path) -> None:
    from PIL import Image
    img = np.tile(np.linspace(0, 255, 48, dtype=np.uint8), (48, 1))
    path = tmp_path / "photo_gray.jpg"
    Image.fromarray(img, "L").save(path)

    _, profile = ingest.load(path)
    assert profile["bands"] == {"gray": 0}
    assert profile["has_geo"] is False


def test_profile_for_api_is_json_safe(s2_agri: Path) -> None:
    import json
    _, profile = ingest.load(s2_agri)
    out = ingest.profile_for_api(profile)
    json.dumps(out)  # must not raise
    assert out["cloud_pct"] is not None and out["cloud_pct"] > 0
