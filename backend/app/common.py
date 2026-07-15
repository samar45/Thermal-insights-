"""Shared raster helpers used by analyzers (analyzers never import each other)."""
from __future__ import annotations

import numpy as np
from rasterio.warp import Resampling, reproject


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


def otsu_threshold(values: np.ndarray, bins: int = 256) -> float:
    """Otsu's method: threshold maximising between-class variance.

    Input: 1-D array of finite values. Raises ValueError when the input is
    empty or constant (no threshold exists).
    """
    vals = values[np.isfinite(values)]
    if vals.size == 0 or float(vals.min()) == float(vals.max()):
        raise ValueError("cannot threshold empty or constant data")
    hist, edges = np.histogram(vals, bins=bins)
    centers = (edges[:-1] + edges[1:]) / 2
    w = hist.astype(np.float64)
    p = w / w.sum()
    omega = np.cumsum(p)
    mu = np.cumsum(p * centers)
    mu_t = mu[-1]
    with np.errstate(divide="ignore", invalid="ignore"):
        sigma_b = (mu_t * omega - mu) ** 2 / (omega * (1.0 - omega))
    sigma_b[~np.isfinite(sigma_b)] = 0.0
    return float(centers[int(np.argmax(sigma_b))])


def reproject_to_grid(arr: np.ndarray, src_profile: dict, dst_profile: dict,
                      resampling: Resampling = Resampling.bilinear) -> np.ndarray:
    """Warp a single-band float array from image B's grid onto image A's grid.

    Both profiles must be georeferenced. NaN is the nodata value on both sides.
    Non-geo pairs must be pixel-aligned (same shape) — returned unchanged then;
    a shape mismatch raises ValueError.
    """
    if not (src_profile.get("has_geo") and dst_profile.get("has_geo")):
        if arr.shape != (dst_profile["height"], dst_profile["width"]):
            raise ValueError("pair without georeference must have identical size")
        return arr
    dst = np.full((dst_profile["height"], dst_profile["width"]), np.nan,
                  dtype=np.float32)
    reproject(
        source=arr.astype(np.float32), destination=dst,
        src_transform=src_profile["transform"], src_crs=src_profile["crs"],
        dst_transform=dst_profile["transform"], dst_crs=dst_profile["crs"],
        src_nodata=np.nan, dst_nodata=np.nan, resampling=resampling,
    )
    return dst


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
