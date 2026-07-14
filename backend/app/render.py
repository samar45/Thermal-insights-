"""Array -> colormapped PNG / GeoTIFF, legends, true-colour composite.

Fixed, documented colormaps: NDVI RdYlGn (-1..1), thermal magma, change RdBu.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
import numpy as np
import rasterio

matplotlib.use("Agg")
from matplotlib import colormaps  # noqa: E402
from PIL import Image  # noqa: E402

from app.common import array_stats, band, valid_mask  # noqa: E402


def save_geotiff(arr: np.ndarray, profile: dict, path: Path) -> None:
    """Write a float32 single-band GeoTIFF keeping source CRS/transform."""
    with rasterio.open(
        path, "w", driver="GTiff", height=arr.shape[0], width=arr.shape[1],
        count=1, dtype="float32", crs=profile.get("crs"),
        transform=profile.get("transform"), nodata=float(np.nan),
    ) as dst:
        dst.write(arr.astype(np.float32), 1)


def colormap_png(arr: np.ndarray, path: Path, cmap: str,
                 vmin: float, vmax: float) -> None:
    """Render a float array to RGBA PNG; NaN pixels transparent."""
    span = vmax - vmin if vmax != vmin else 1.0
    scaled = np.clip((arr - vmin) / span, 0, 1)
    rgba = (colormaps[cmap](scaled) * 255).astype(np.uint8)
    rgba[..., 3] = np.where(np.isfinite(arr), 255, 0)
    Image.fromarray(rgba, "RGBA").save(path)


def categorical_png(labels: np.ndarray, path: Path, colors: list[str]) -> None:
    """Render integer class labels (NaN-safe float array or int array) to PNG.

    Colors are #RRGGBB or #RRGGBBAA (e.g. "#00000000" = fully transparent class).
    """
    h, w = labels.shape
    rgba = np.zeros((h, w, 4), dtype=np.uint8)
    finite = np.isfinite(labels.astype(np.float32))
    for cls, hexcol in enumerate(colors):
        r, g, b = (int(hexcol[i:i + 2], 16) for i in (1, 3, 5))
        a = int(hexcol[7:9], 16) if len(hexcol) == 9 else 255
        sel = finite & (labels == cls)
        rgba[sel] = (r, g, b, a)
    Image.fromarray(rgba, "RGBA").save(path)


def gradient_legend(label: str, cmap: str, vmin: float, vmax: float) -> dict:
    return {"type": "gradient", "label": label, "cmap": cmap,
            "vmin": vmin, "vmax": vmax}


def classes_legend(label: str, entries: list[tuple[str, str]]) -> dict:
    return {"type": "classes", "label": label,
            "entries": [{"color": c, "label": text} for c, text in entries]}


def _stretch(arr: np.ndarray) -> np.ndarray:
    """2-98 percentile stretch to 0..1 with mild gamma for display."""
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return np.zeros_like(arr)
    lo, hi = np.percentile(finite, 2), np.percentile(finite, 98)
    span = hi - lo if hi > lo else 1.0
    return np.clip((arr - lo) / span, 0, 1) ** 0.9


def true_color(stack: np.ndarray, profile: dict, out_dir: Path) -> dict | None:
    """RGB composite layer dict, or None when no red/green/blue bands."""
    names = profile["bands"]
    if {"red", "green", "blue"} <= names.keys():
        anchor = "red"
        rgb = np.dstack([_stretch(band(stack, profile, n)) for n in ("red", "green", "blue")])
    elif "gray" in names:  # plain grayscale photo
        anchor = "gray"
        g = _stretch(band(stack, profile, "gray"))
        rgb = np.dstack([g, g, g])
    else:
        return None
    alpha = np.isfinite(band(stack, profile, anchor))
    rgba = np.dstack([(np.nan_to_num(rgb) * 255).astype(np.uint8),
                      (alpha * 255).astype(np.uint8)])
    png = out_dir / "true_color.png"
    Image.fromarray(rgba, "RGBA").save(png)
    return {
        "name": "True colour",
        "png_path": png.name,
        "geotiff_path": None,
        "legend": {"type": "none", "label": "True colour (2-98% stretch)"},
        "stats": {anchor: array_stats(band(stack, profile, anchor), valid_mask(stack, profile))},
    }
