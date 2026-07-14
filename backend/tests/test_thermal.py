from __future__ import annotations

from pathlib import Path

import numpy as np

from app import ingest
from app.analyzers import thermal


def test_to_celsius_unit_detection() -> None:
    # Landsat C2 DN: 43000 -> 43000*0.00341802+149 = 295.97 K -> 22.83 C
    dn = np.array([[43000.0]], dtype=np.float32)
    np.testing.assert_allclose(thermal.to_celsius(dn), [[22.827]], atol=0.01)
    # Kelvin passthrough
    k = np.array([[300.0]], dtype=np.float32)
    np.testing.assert_allclose(thermal.to_celsius(k), [[26.85]], atol=0.01)
    # Already Celsius
    c = np.array([[35.0]], dtype=np.float32)
    np.testing.assert_allclose(thermal.to_celsius(c), [[35.0]])


def test_analyze_flags_hot_block(landsat_thermal: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(landsat_thermal)
    profile["out_dir"] = tmp_path
    result = thermal.analyze(stack, profile)

    names = [layer["name"] for layer in result["layers"]]
    assert "Surface temperature (°C)" in names
    assert "Thermal hotspots" in names
    for layer in result["layers"]:
        assert (tmp_path / layer["png_path"]).exists()

    fi = result["findings_input"]
    # hot block was written at ~317 K = ~44 C; background ~296 K = ~23 C
    assert 42 <= fi["max_temp_c"] <= 46
    assert 21 <= fi["mean_temp_c"] <= 26
    assert fi["hotspot_pct"] <= 6  # top-5% percentile threshold
    assert fi["hotspot_threshold_c"] < fi["max_temp_c"]
