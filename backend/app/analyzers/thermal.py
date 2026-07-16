"""Thermal analyzer — the hero product.

Renders land-surface temperature in real °C, flags the hottest zones, and
computes an Urban Heat Island (UHI) signal: how much hotter built-up / bare
ground runs than vegetated ground in the same scene. When red+nir bands are
present it classes pixels by NDVI (inline band math — it does not import the
indices analyzer) to define the "urban/bare" vs "vegetation" populations.

Temperature conversion (already atmospherically corrected in Landsat C2 L2):
  ST_B10 DN -> Kelvin = DN*0.00341802 + 149 ; Celsius = Kelvin - 273.15
"""
from __future__ import annotations

import numpy as np

from app.common import array_stats, band, safe_ratio, valid_mask
from app.render import categorical_png, classes_legend, colormap_png, gradient_legend, save_geotiff

REQUIRES = {"bands": ["thermal"], "pair": False, "max_resolution_m": None}

HOTSPOT_PERCENTILE = 95.0
VEG_NDVI = 0.4     # NDVI above this = vegetation (the cool population)
BUILT_NDVI = 0.2   # NDVI below this = built-up / bare (the hot population)


def to_celsius(t: np.ndarray) -> np.ndarray:
    """Best-effort unit detection.

    Landsat C2 L2 ST_B10 digital numbers (median >> 1000): K = DN*0.00341802+149.
    Kelvin (median 150-380): subtract 273.15. Otherwise assume already Celsius.
    """
    med = float(np.nanmedian(t))
    if med > 1000:
        return (t * 0.00341802 + 149.0) - 273.15
    if 150 < med < 380:
        return t - 273.15
    return t


def _uhi_signal(stack: np.ndarray, profile: dict, temp: np.ndarray,
                finite: np.ndarray) -> dict:
    """Urban Heat Island: mean(built/bare temp) − mean(vegetation temp).

    Returns {} when red/nir are unavailable or a population is too small.
    """
    if not {"red", "nir"} <= profile["bands"].keys():
        return {}
    ndvi = safe_ratio(band(stack, profile, "nir") - band(stack, profile, "red"),
                      band(stack, profile, "nir") + band(stack, profile, "red"))
    veg = finite & (ndvi > VEG_NDVI)
    built = finite & (ndvi < BUILT_NDVI)
    if int(veg.sum()) < 50 or int(built.sum()) < 50:
        return {}
    veg_mean = float(temp[veg].mean())
    built_mean = float(temp[built].mean())
    return {
        "uhi_signal_c": round(built_mean - veg_mean, 1),
        "urban_mean_c": round(built_mean, 1),
        "vegetation_mean_c": round(veg_mean, 1),
    }


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir = profile["out_dir"]
    mask = valid_mask(stack, profile)
    temp = to_celsius(band(stack, profile, "thermal").astype(np.float32))
    temp[~mask] = np.nan

    stats = array_stats(temp)
    finite = np.isfinite(temp)
    if not finite.any():
        raise ValueError("no valid thermal pixels (is this a raw thermal band?)")

    vals = temp[finite]
    p90 = round(float(np.percentile(vals, 90)), 1)
    p95 = round(float(np.percentile(vals, HOTSPOT_PERCENTILE)), 1)
    hotspot = np.where(finite, (temp >= p95).astype(np.float32), np.nan)
    hotspot_pct = round(float((vals >= p95).sum()) / finite.sum() * 100, 1)

    lst_png, lst_tif = out_dir / "lst.png", out_dir / "lst.tif"
    colormap_png(temp, lst_png, "turbo", stats["p2"], stats["p98"])
    save_geotiff(temp, profile, lst_tif)

    hot_png = out_dir / "thermal_hotspots.png"
    categorical_png(hotspot, hot_png, ["#00000000", "#ff2d00"])

    findings_input = {
        "mean_temp_c": round(stats["mean"], 1), "max_temp_c": round(stats["max"], 1),
        "min_temp_c": round(stats["min"], 1), "p90_temp_c": p90, "p95_temp_c": p95,
        "hotspot_threshold_c": p95, "hotspot_pct": hotspot_pct,
    }
    findings_input.update(_uhi_signal(stack, profile, temp, finite))

    # tiles the UI shows as a Hydrosat-style thermal summary
    summary = {"valid_pixel_pct": stats["valid_pixel_pct"], **findings_input}
    return {
        "layers": [
            {"name": "Surface temperature (°C)", "png_path": lst_png.name,
             "geotiff_path": lst_tif.name,
             "legend": gradient_legend("Surface temperature (°C)", "turbo",
                                       stats["p2"], stats["p98"]),
             "stats": summary},
            {"name": "Thermal hotspots", "png_path": hot_png.name,
             "geotiff_path": None,
             "legend": classes_legend("Thermal hotspots", [
                 ("#ff2d00", f"Hottest {round(100 - HOTSPOT_PERCENTILE, 1)}% "
                             f"(≥ {p95} °C)")]),
             "stats": {"hotspot_pct": hotspot_pct,
                       "valid_pixel_pct": stats["valid_pixel_pct"]}},
        ],
        "stats": summary,
        "findings_input": findings_input,
    }
