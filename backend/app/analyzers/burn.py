"""dNBR burn-severity analyzer for a before/after image pair.

Standard USGS-style differenced Normalised Burn Ratio (dNBR):

    NBR   = (nir - swir22) / (nir + swir22)
    dNBR  = NBR_before - NBR_after        # positive = vegetation lost / burned

Severity thresholds on dNBR: low 0.27-0.44, moderate 0.44-0.66, high >= 0.66.

Gating heuristic (false-positive reduction)
-------------------------------------------
Agricultural clearing / harvest and standing crops turning to bare soil can
produce a strong positive dNBR that mimics fire. To avoid flagging those as
burns, a pixel is only classed as burned when ALL of the following hold:

    * dNBR       >= 0.27   (meaningful drop in the burn ratio)
    * NBR_after  < -0.25   (the post-scene really looks charred, not just bare)
    * NDVI_before > 0.25   (there was live vegetation to burn)

The NDVI-before gate is skipped when no red band is available. Even with these
gates, agricultural clearing can still occasionally mimic a burn signal, so
results are heuristic and meant for triage, not adjudication.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy import ndimage

from app.common import band, reproject_to_grid, safe_ratio, valid_mask
from app.render import (
    categorical_png,
    classes_legend,
    colormap_png,
    gradient_legend,
    save_geotiff,
)

REQUIRES = {"bands": ["nir", "swir22"], "pair": True, "max_resolution_m": None}

# dNBR severity break points
LOW = 0.27
MODERATE = 0.44
HIGH = 0.66
# gating thresholds
NBR_AFTER_MAX = -0.25
NDVI_BEFORE_MIN = 0.25

SEVERITY_COLORS = ["#00000000", "#ffd54f", "#ff8f00", "#b71c1c"]


def _nbr(stack: np.ndarray, profile: dict) -> np.ndarray:
    """NBR = (nir - swir22) / (nir + swir22) as float32."""
    nir = band(stack, profile, "nir")
    swir = band(stack, profile, "swir22")
    return safe_ratio(nir - swir, nir + swir)


def _ndvi(stack: np.ndarray, profile: dict) -> np.ndarray:
    """NDVI = (nir - red) / (nir + red) as float32."""
    nir = band(stack, profile, "nir")
    red = band(stack, profile, "red")
    return safe_ratio(nir - red, nir + red)


def _severity(dnbr: np.ndarray, nbr_after: np.ndarray, valid: np.ndarray,
              ndvi_before: np.ndarray | None) -> np.ndarray:
    """Per-pixel severity labels (0 unburned, 1 low, 2 moderate, 3 high).

    Invalid pixels are NaN so the categorical renderer leaves them blank.
    """
    labels = np.full(dnbr.shape, np.nan, dtype=np.float32)
    labels[valid] = 0.0
    gate = valid & (dnbr >= LOW) & (nbr_after < NBR_AFTER_MAX)
    if ndvi_before is not None:
        gate &= ndvi_before > NDVI_BEFORE_MIN
    labels[gate & (dnbr < MODERATE)] = 1.0
    labels[gate & (dnbr >= MODERATE) & (dnbr < HIGH)] = 2.0
    labels[gate & (dnbr >= HIGH)] = 3.0
    return labels


def _largest_component(burned: np.ndarray) -> tuple[list[int], int]:
    """Centroid [row, col] and pixel size of the largest burned blob."""
    labelled, n = ndimage.label(burned)
    sizes = ndimage.sum_labels(burned, labelled, index=range(1, n + 1))
    lab = int(np.argmax(sizes)) + 1
    rows, cols = np.nonzero(labelled == lab)
    centroid = [round(float(rows.mean())), round(float(cols.mean()))]
    return centroid, int(sizes[lab - 1])


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir: Path = profile["out_dir"]
    stack_b = profile.get("stack_b")
    profile_b = profile.get("profile_b")
    if stack_b is None or profile_b is None:
        raise ValueError("second image missing from pair")
    if not {"nir", "swir22"} <= profile_b["bands"].keys():
        raise ValueError("second image lacks nir/swir22 bands")

    nbr_before = _nbr(stack, profile)
    nbr_before[~valid_mask(stack, profile)] = np.nan

    nbr_after_b = _nbr(stack_b, profile_b)
    cloud_b = profile_b.get("cloud_mask")
    if cloud_b is not None:
        nbr_after_b[cloud_b] = np.nan
    nbr_after = reproject_to_grid(nbr_after_b, profile_b, profile)

    dnbr = (nbr_before - nbr_after).astype(np.float32)
    valid = np.isfinite(dnbr)
    if not valid.any():
        raise ValueError("no jointly valid pixels")

    ndvi_before: np.ndarray | None = None
    if "red" in profile["bands"]:
        ndvi_before = _ndvi(stack, profile)

    labels = _severity(dnbr, nbr_after, valid, ndvi_before)
    burned = np.isfinite(labels) & (labels > 0)
    n_valid = int(valid.sum())

    low_pct = round(float((labels == 1).sum()) / n_valid * 100, 2)
    moderate_pct = round(float((labels == 2).sum()) / n_valid * 100, 2)
    high_pct = round(float((labels == 3).sum()) / n_valid * 100, 2)
    burned_pct = round(float(burned.sum()) / n_valid * 100, 2)
    dnbr_p98 = round(float(np.percentile(dnbr[valid], 98)), 3)

    dnbr_png, dnbr_tif = out_dir / "dnbr.png", out_dir / "dnbr.tif"
    colormap_png(dnbr, dnbr_png, "RdYlGn_r", -1.0, 1.0)
    save_geotiff(dnbr, profile, dnbr_tif)

    sev_png = out_dir / "burn_severity.png"
    categorical_png(labels, sev_png, SEVERITY_COLORS)

    stats = {
        "valid_pixel_pct": round(n_valid / dnbr.size * 100, 2),
        "burned_pct": burned_pct,
        "low_pct": low_pct,
        "moderate_pct": moderate_pct,
        "high_pct": high_pct,
        "dnbr_p98": dnbr_p98,
    }

    findings_input: dict = {
        "burned_pct": burned_pct,
        "moderate_plus_pct": round(moderate_pct + high_pct, 2),
        "high_pct": high_pct,
    }
    if burned_pct > 0:
        centroid, size_px = _largest_component(burned)
        findings_input["largest_burn_rowcol"] = centroid
        res = profile.get("resolution_m")
        if res:
            findings_input["largest_burn_ha"] = round(size_px * res * res / 10_000, 2)

    return {
        "layers": [
            {"name": "dNBR (burn ratio change)", "png_path": dnbr_png.name,
             "geotiff_path": dnbr_tif.name,
             "legend": gradient_legend("dNBR", "RdYlGn_r", -1.0, 1.0),
             "stats": stats},
            {"name": "Burn severity", "png_path": sev_png.name,
             "geotiff_path": None,
             "legend": classes_legend("Burn severity", [
                 (SEVERITY_COLORS[1], f"low severity — {low_pct}%"),
                 (SEVERITY_COLORS[2], f"moderate severity — {moderate_pct}%"),
                 (SEVERITY_COLORS[3], f"high severity — {high_pct}%")]),
             "stats": stats},
        ],
        "stats": stats,
        "findings_input": findings_input,
    }
