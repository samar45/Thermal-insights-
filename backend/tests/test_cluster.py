from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from app import ingest
from app.analyzers import cluster


def test_four_class_landcover_with_auto_labels(s2_agri: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(s2_agri)
    profile["out_dir"] = tmp_path
    result = cluster.analyze(stack, profile)

    layer = result["layers"][0]
    assert layer["name"] == "Land cover (k-means)"
    assert (tmp_path / layer["png_path"]).exists()
    assert (tmp_path / layer["geotiff_path"]).exists()
    assert len(layer["legend"]["entries"]) == 4

    classes = result["stats"]["classes"]
    assert len(classes) == 4
    assert abs(sum(classes.values()) - 100) < 1.0
    # the synthetic scene has a lake and dense crops — labels must reflect that
    joined = " ".join(classes).lower()
    assert "water" in joined
    assert "vegetation" in joined

    fi = result["findings_input"]
    assert fi["dominant_pct"] == max(classes.values())


def test_rgb_photo_clusters_without_semantic_labels(tmp_path: Path) -> None:
    """No nir/swir -> clusters still form but stay 'class N', never guessed."""
    from PIL import Image
    rng = np.random.default_rng(0)
    img = np.zeros((96, 96, 3), dtype=np.uint8)
    img[:48] = (200, 60, 60)
    img[48:] = (40, 180, 90)
    img += rng.integers(0, 20, img.shape, dtype=np.uint8)
    path = tmp_path / "photo.png"
    Image.fromarray(img, "RGB").save(path)

    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    result = cluster.analyze(stack, profile)
    names = list(result["stats"]["classes"])
    assert all(n.startswith("class ") for n in names)


def test_label_zero_denominator_gives_no_evidence() -> None:
    """All-zero band means -> None, never a fabricated 'bare soil' label."""
    assert cluster._label({"nir": 0.0, "red": 0.0, "green": 0.0,
                           "swir16": 0.0}) is None


def test_single_band_raises_clean_skip(tmp_path: Path) -> None:
    from PIL import Image
    img = np.full((64, 64), 128, dtype=np.uint8)
    path = tmp_path / "gray.png"
    Image.fromarray(img, "L").save(path)
    stack, profile = ingest.load(path)
    profile["out_dir"] = tmp_path
    with pytest.raises(ValueError, match="reflectance bands"):
        cluster.analyze(stack, profile)
