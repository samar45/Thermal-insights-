"""Shared raster helpers used by analyzers (analyzers never import each other)."""
from __future__ import annotations

import numpy as np


def valid_mask(stack: np.ndarray, profile: dict) -> np.ndarray:
    """(H, W) bool mask: pixel is finite in every band and not cloud/shadow."""
    mask = np.isfinite(stack).all(axis=0)
    cloud = profile.get("cloud_mask")
    if cloud is not None:
        mask &= ~cloud
    return mask


def band(stack: np.ndarray, profile: dict, name: str) -> np.ndarray:
    """Float32 (H, W) view of a semantic band."""
    return stack[profile["bands"][name]]


def safe_ratio(num: np.ndarray, den: np.ndarray) -> np.ndarray:
    """Elementwise num/den with zero/NaN denominators -> NaN (nodata)."""
    with np.errstate(divide="ignore", invalid="ignore"):
        out = num / den
    out[~np.isfinite(out)] = np.nan
    return out


def array_stats(arr: np.ndarray, mask: np.ndarray | None = None) -> dict:
    """Stats over valid (finite, unmasked) pixels; always reports valid_pixel_pct."""
    finite = np.isfinite(arr)
    if mask is not None:
        finite &= mask
    total = arr.size
    vals = arr[finite]
    if vals.size == 0:
        return {"valid_pixel_pct": 0.0, "min": None, "max": None, "mean": None,
                "std": None, "p2": None, "p50": None, "p98": None}
    return {
        "valid_pixel_pct": round(float(finite.sum()) / total * 100, 2),
        "min": round(float(vals.min()), 4),
        "max": round(float(vals.max()), 4),
        "mean": round(float(vals.mean()), 4),
        "std": round(float(vals.std()), 4),
        "p2": round(float(np.percentile(vals, 2)), 4),
        "p50": round(float(np.percentile(vals, 50)), 4),
        "p98": round(float(np.percentile(vals, 98)), 4),
    }
