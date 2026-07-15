from __future__ import annotations

from pathlib import Path

import numpy as np

from app import ingest
from app.analyzers import anomaly
from tests import make_fixtures


def test_flags_injected_hot_block(synthetic_anomaly: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(synthetic_anomaly)
    profile["out_dir"] = tmp_path
    result = anomaly.analyze(stack, profile)

    fi = result["findings_input"]
    assert fi["n_anomalous_blocks"] >= 1
    # the injected block is rows 80:96, cols 80:96 -> centre (88, 88)
    r0, c0 = (make_fixtures.ANOMALY_BLOCK[0].start,
              make_fixtures.ANOMALY_BLOCK[1].start)
    top_r, top_c = fi["top_anomaly_rowcol"]
    assert r0 <= top_r < r0 + 16
    assert c0 <= top_c < c0 + 16
    # anomaly must stay a small fraction of the quiet scene
    assert fi["anomaly_pct"] < 5

    for layer in result["layers"]:
        assert (tmp_path / layer["png_path"]).exists()
        assert "valid_pixel_pct" in layer["stats"]


def test_non_multiple_of_block_size(tmp_path: Path) -> None:
    """A 100x108 image (not a multiple of 16) must not crash or misalign."""
    import rasterio
    from rasterio.transform import from_origin
    rng = np.random.default_rng(2)
    arr = rng.normal(1000, 30, (100, 108)).astype(np.uint16)
    path = tmp_path / "odd.tif"
    with rasterio.open(path, "w", driver="GTiff", height=100, width=108,
                       count=1, dtype="uint16", crs="EPSG:32643",
                       transform=from_origin(0, 0, 10, 10), nodata=0) as dst:
        dst.write(arr, 1)
        dst.set_band_description(1, "B04")

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    result = anomaly.analyze(stack, profile)
    assert result["stats"]["n_blocks"] == (100 // 16) * (108 // 16)
    assert (tmp_path / "anomaly_score.png").exists()


def test_quiet_scene_flags_little(tmp_path: Path) -> None:
    """A pure-noise scene should flag (almost) nothing."""
    import rasterio
    from rasterio.transform import from_origin
    rng = np.random.default_rng(1)
    arr = rng.normal(1000, 30, (2, 192, 192)).astype(np.uint16)
    path = tmp_path / "quiet.tif"
    with rasterio.open(path, "w", driver="GTiff", height=192, width=192,
                       count=2, dtype="uint16", crs="EPSG:32643",
                       transform=from_origin(0, 0, 10, 10), nodata=0) as dst:
        dst.write(arr[0], 1)
        dst.set_band_description(1, "B04")
        dst.write(arr[1], 2)
        dst.set_band_description(2, "B08")

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    result = anomaly.analyze(stack, profile)
    assert result["findings_input"]["anomaly_pct"] < 2


def test_rx_flags_injected_block(synthetic_anomaly: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(synthetic_anomaly)
    profile["out_dir"] = tmp_path
    result = anomaly.analyze(stack, profile)

    fi = result["findings_input"]
    assert fi["rx_anomaly_pct"] > 0
    r0, c0 = (make_fixtures.ANOMALY_BLOCK[0].start,
              make_fixtures.ANOMALY_BLOCK[1].start)
    top_r, top_c = fi["top_rx_rowcol"]
    assert r0 <= top_r < r0 + 16
    assert c0 <= top_c < c0 + 16

    rx_layers = [l for l in result["layers"] if l["name"] == "RX anomaly (pixel)"]
    assert len(rx_layers) == 1
    assert (tmp_path / rx_layers[0]["png_path"]).exists()


def test_rx_quiet_scene(tmp_path: Path) -> None:
    """A pure-noise 2-band scene should flag (almost) no RX pixels."""
    import rasterio
    from rasterio.transform import from_origin
    rng = np.random.default_rng(1)
    arr = rng.normal(1000, 30, (2, 192, 192)).astype(np.uint16)
    path = tmp_path / "quiet_rx.tif"
    with rasterio.open(path, "w", driver="GTiff", height=192, width=192,
                       count=2, dtype="uint16", crs="EPSG:32643",
                       transform=from_origin(0, 0, 10, 10), nodata=0) as dst:
        dst.write(arr[0], 1)
        dst.set_band_description(1, "B04")
        dst.write(arr[1], 2)
        dst.set_band_description(2, "B08")

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    result = anomaly.analyze(stack, profile)
    assert result["findings_input"]["rx_anomaly_pct"] < 1.0
