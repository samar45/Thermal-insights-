"""Thermal analyzer: land-surface temperature render + percentile hotspots."""
from __future__ import annotations

import numpy as np

from app.common import array_stats, band, valid_mask
from app.render import categorical_png, classes_legend, colormap_png, gradient_legend, save_geotiff

REQUIRES = {"bands": ["thermal"], "pair": False, "max_resolution_m": None}

HOTSPOT_PERCENTILE = 95.0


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


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir = profile["out_dir"]
    mask = valid_mask(stack, profile)
    temp = to_celsius(band(stack, profile, "thermal").astype(np.float32))
    temp[~mask] = np.nan

    stats = array_stats(temp)
    finite = np.isfinite(temp)
    if not finite.any():
        return {"layers": [], "stats": {"temperature_c": stats},
                "findings_input": {}}

    p95 = float(np.percentile(temp[finite], HOTSPOT_PERCENTILE))
    hotspot = np.where(finite, (temp >= p95).astype(np.float32), np.nan)
    hotspot_pct = round(float((temp[finite] >= p95).sum()) / finite.sum() * 100, 1)

    lst_png, lst_tif = out_dir / "lst.png", out_dir / "lst.tif"
    colormap_png(temp, lst_png, "magma", stats["p2"], stats["p98"])
    save_geotiff(temp, profile, lst_tif)

    hot_png = out_dir / "thermal_hotspots.png"
    categorical_png(hotspot, hot_png, ["#00000000", "#ff2d00"])

    findings_input = {
        "mean_temp_c": stats["mean"], "max_temp_c": stats["max"],
        "hotspot_threshold_c": round(p95, 1), "hotspot_pct": hotspot_pct,
    }
    return {
        "layers": [
            {"name": "Surface temperature (°C)", "png_path": lst_png.name,
             "geotiff_path": lst_tif.name,
             "legend": gradient_legend("Surface temperature (°C)", "magma",
                                       stats["p2"], stats["p98"]),
             "stats": stats},
            {"name": "Thermal hotspots", "png_path": hot_png.name,
             "geotiff_path": None,
             "legend": classes_legend("Thermal hotspots", [
                 ("#ff2d00", f"Hottest {round(100 - HOTSPOT_PERCENTILE, 1)}% "
                             f"(≥ {p95:.1f} °C)")]),
             "stats": {"hotspot_pct": hotspot_pct,
                       "valid_pixel_pct": stats["valid_pixel_pct"]}},
        ],
        "stats": {"temperature_c": stats, "hotspot_pct": hotspot_pct,
                  "valid_pixel_pct": stats["valid_pixel_pct"]},
        "findings_input": findings_input,
    }
