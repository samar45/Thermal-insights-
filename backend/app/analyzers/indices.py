"""Spectral indices analyzer: NDVI, water, and a visible-light fallback.

Computes every index the available bands support. With infrared (NIR) present
we use NDVI for vegetation and MNDWI/NDWI for water. With only red/green/blue
(an ordinary photo or RGB drone frame) we fall back to VARI, a visible-band
greenness estimate — less accurate than NDVI but it means plain images still
produce a result. All math in float32 on nodata/cloud-masked data.
"""
from __future__ import annotations

from typing import Callable

import numpy as np

from app.common import array_stats, band, safe_ratio, valid_mask
from app.render import colormap_png, gradient_legend, save_geotiff

# No hard band requirement: each index self-gates below, so the analyzer runs
# for both multispectral and plain RGB imagery.
REQUIRES = {"bands": [], "pair": False, "max_resolution_m": None}


def ndvi(nir: np.ndarray, red: np.ndarray) -> np.ndarray:
    return safe_ratio(nir - red, nir + red)


def ndwi(green: np.ndarray, nir: np.ndarray) -> np.ndarray:
    return safe_ratio(green - nir, green + nir)


def mndwi(green: np.ndarray, swir16: np.ndarray) -> np.ndarray:
    return safe_ratio(green - swir16, green + swir16)


def ndbi(swir16: np.ndarray, nir: np.ndarray) -> np.ndarray:
    return safe_ratio(swir16 - nir, swir16 + nir)


def nbr(nir: np.ndarray, swir22: np.ndarray) -> np.ndarray:
    return safe_ratio(nir - swir22, nir + swir22)


def vari(green: np.ndarray, red: np.ndarray, blue: np.ndarray) -> np.ndarray:
    """Visible Atmospherically Resistant Index — vegetation from RGB only."""
    return safe_ratio(green - red, green + red - blue)


def evi(nir: np.ndarray, red: np.ndarray, blue: np.ndarray) -> np.ndarray:
    """EVI needs 0-1 reflectance; DN-scaled inputs (S2 L2A 0-10000) are rescaled."""
    if not np.isfinite(red).any():
        return np.full_like(red, np.nan)
    scale = 10000.0 if np.nanpercentile(red, 98) > 1.5 else 1.0
    n, r, b = nir / scale, red / scale, blue / scale
    out = 2.5 * safe_ratio(n - r, n + 6.0 * r - 7.5 * b + 1.0)
    out[np.abs(out) > 2] = np.nan  # artefacts where the denominator nears zero
    return out


# Focused POC: vegetation + water only, each physically defined with a fixed
# ramp. MNDWI (green+swir) is the better water index; NDWI is the fallback when
# there is no shortwave-infrared band.
SPECS: dict[str, tuple[list[str], "Callable[..., np.ndarray]", str, float, float]] = {
    "NDVI": (["nir", "red"], ndvi, "RdYlGn", -1.0, 1.0),
    "MNDWI": (["green", "swir16"], mndwi, "BrBG", -1.0, 1.0),
    "NDWI": (["green", "nir"], ndwi, "BrBG", -1.0, 1.0),
    "Vegetation (visible)": (["green", "red", "blue"], vari, "RdYlGn", -0.4, 0.4),
}


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir = profile["out_dir"]
    mask = valid_mask(stack, profile)
    layers: list[dict] = []
    stats: dict[str, dict] = {}
    computed: dict[str, np.ndarray] = {}

    for name, (needs, func, cmap, vmin, vmax) in SPECS.items():
        if not all(b in profile["bands"] for b in needs):
            continue
        if name == "NDWI" and "MNDWI" in computed:
            continue  # only one water index — MNDWI wins when SWIR is present
        if name == "Vegetation (visible)" and "NDVI" in computed:
            continue  # infrared NDVI is better; only fall back to VARI without it
        arr = func(*[band(stack, profile, b) for b in needs])
        arr = arr.astype(np.float32)
        arr[~mask] = np.nan
        computed[name] = arr

        slug = name.split()[0].lower()
        png = out_dir / f"{slug}.png"
        tif = out_dir / f"{slug}.tif"
        colormap_png(arr, png, cmap, vmin, vmax)
        save_geotiff(arr, profile, tif)
        stats[name] = array_stats(arr)
        layers.append({
            "name": name,
            "png_path": png.name,
            "geotiff_path": tif.name,
            "legend": gradient_legend(name, cmap, vmin, vmax),
            "stats": stats[name],
        })

    if not layers:
        raise ValueError("no index computable from these bands "
                         "(need red+nir, or plain red/green/blue)")
    findings_input = _aggregate(computed)
    return {"layers": layers, "stats": stats, "findings_input": findings_input}


def _aggregate(computed: dict[str, np.ndarray]) -> dict:
    """Scene-level fractions the rules engine turns into findings."""
    out: dict[str, float] = {}
    nd = computed.get("NDVI")
    if nd is not None and np.isfinite(nd).any():
        valid = np.isfinite(nd)
        n = int(valid.sum())
        out["ndvi_mean"] = round(float(np.nanmean(nd)), 3)
        out["dense_veg_pct"] = round(float((nd[valid] > 0.6).sum()) / n * 100, 1)
        out["sparse_veg_pct"] = round(float((nd[valid] < 0.2).sum()) / n * 100, 1)
    water = computed.get("MNDWI", computed.get("NDWI"))
    if water is not None and np.isfinite(water).any():
        valid = np.isfinite(water)
        n = int(valid.sum())
        thr = 0.0 if "MNDWI" in computed else 0.15
        out["water_pct"] = round(float((water[valid] > thr).sum()) / n * 100, 1)
    va = computed.get("Vegetation (visible)")
    if nd is None and va is not None and np.isfinite(va).any():
        valid = np.isfinite(va)
        n = int(valid.sum())
        out["vari_mean"] = round(float(np.nanmean(va)), 3)
        out["visible_green_pct"] = round(float((va[valid] > 0.05).sum()) / n * 100, 1)
    return out
