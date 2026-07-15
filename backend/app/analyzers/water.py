"""Surface-water mapping via a water index + Otsu thresholding.

Water is separated from land with a normalised water index: MNDWI
(green - swir16) / (green + swir16) when a SWIR-1.6 band is present, otherwise
NDWI (green - nir) / (green + nir). Water is bright (positive) in both.

Otsu's method finds the histogram split that maximises between-class variance,
so it adapts to each scene without a hand-tuned threshold. But Otsu always
returns *some* split even for a water-free scene: it will happily cut a
unimodal land histogram in half. To avoid inventing a lake in dry imagery we
add a sanity guard — the bright class is only accepted as water when its mean
index value is positive (physically, standing water sits above 0); otherwise we
report zero water while still surfacing the computed Otsu threshold.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy import ndimage

from app.common import array_stats, band, otsu_threshold, safe_ratio, valid_mask
from app.render import categorical_png, classes_legend, save_geotiff

REQUIRES = {"bands": ["green"], "pair": False, "max_resolution_m": None}

MIN_BODY_PX = 5
WATER_COLOR = "#2196f3"
CLASS_COLORS = ["#00000000", WATER_COLOR]


def _water_index(stack: np.ndarray, profile: dict) -> tuple[np.ndarray, str]:
    """Return (index array, index name) or raise ValueError to self-skip."""
    bands = profile["bands"]
    green = band(stack, profile, "green")
    if "swir16" in bands:
        swir = band(stack, profile, "swir16")
        return safe_ratio(green - swir, green + swir), "MNDWI"
    if "nir" in bands:
        nir = band(stack, profile, "nir")
        return safe_ratio(green - nir, green + nir), "NDWI"
    raise ValueError("needs green + (swir16 or nir) to map water")


def _largest_body(mask: np.ndarray) -> dict:
    """Connected-component stats on a boolean water mask (4-connectivity).

    Bodies smaller than MIN_BODY_PX are ignored. Returns n_water_bodies plus
    the largest body's size/centroid, or an empty-water summary.
    """
    labels, n_labels = ndimage.label(mask)
    if n_labels == 0:
        return {"n_water_bodies": 0}
    sizes = np.bincount(labels.ravel())[1:]  # drop background (label 0)
    big = np.nonzero(sizes >= MIN_BODY_PX)[0]
    if big.size == 0:
        return {"n_water_bodies": 0}
    largest_label = int(np.argmax(sizes)) + 1
    rows, cols = np.nonzero(labels == largest_label)
    return {
        "n_water_bodies": int(big.size),
        "largest_body_px": int(sizes[largest_label - 1]),
        "largest_body_rowcol": [int(round(rows.mean())), int(round(cols.mean()))],
    }


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir: Path = profile["out_dir"]
    index, index_used = _water_index(stack, profile)

    mask = valid_mask(stack, profile)
    index = np.where(mask, index, np.nan).astype(np.float32)

    finite = np.isfinite(index)
    if not finite.any():
        raise ValueError("no valid pixels for water mapping")

    values = index[finite]
    try:
        threshold = otsu_threshold(values)
    except ValueError:
        threshold = 0.0

    water = finite & (index >= threshold)
    # Sanity guard: reject the bright class unless it is genuinely positive.
    if water.any() and float(index[water].mean()) <= 0.0:
        water = np.zeros_like(water)

    n_valid = int(finite.sum())
    water_px = int(water.sum())
    water_pct = round(water_px / n_valid * 100, 1)

    body = _largest_body(water)
    res = profile.get("resolution_m")
    if res and "largest_body_px" in body:
        body["largest_body_ha"] = round(body["largest_body_px"] * res * res / 10000, 2)

    classes = np.where(mask, 0.0, np.nan).astype(np.float32)
    classes[water] = 1.0
    png = out_dir / "surface_water.png"
    tif = out_dir / "water_index.tif"
    categorical_png(classes, png, CLASS_COLORS)
    save_geotiff(index, profile, tif)

    valid_pixel_pct = array_stats(index)["valid_pixel_pct"]
    stats: dict = {
        "valid_pixel_pct": valid_pixel_pct,
        "water_pct": water_pct,
        "n_water_bodies": body["n_water_bodies"],
        "otsu_threshold": round(float(threshold), 3),
        "index_used": index_used,
    }
    for key in ("largest_body_px", "largest_body_rowcol", "largest_body_ha"):
        if key in body:
            stats[key] = body[key]

    findings_input = {k: v for k, v in stats.items() if k != "valid_pixel_pct"}

    return {
        "layers": [{
            "name": "Surface water",
            "png_path": png.name,
            "geotiff_path": tif.name,
            "legend": classes_legend("Surface water", [
                (WATER_COLOR, f"water ({water_pct}% of valid area)")]),
            "stats": stats,
        }],
        "stats": stats,
        "findings_input": findings_input,
    }
