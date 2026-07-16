"""File parsing, band identification (3-tier), capability profile."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio.enums import ColorInterp

# Cloud/shadow SCL classes masked before stats: 3 shadow, 8/9 cloud, 10 cirrus
CLOUD_SCL_CLASSES = (3, 8, 9, 10)

# Tier 1/2 token -> semantic band name. Tokens are matched uppercase.
TOKEN_MAP: dict[str, str] = {
    # Sentinel-2
    "B01": "coastal", "B02": "blue", "B03": "green", "B04": "red",
    "B05": "rededge1", "B06": "rededge2", "B07": "rededge3",
    "B08": "nir", "B8A": "nir_narrow", "B09": "water_vapour",
    "B11": "swir16", "B12": "swir22", "SCL": "scl",
    # Landsat Collection 2 Level-2
    "SR_B1": "coastal", "SR_B2": "blue", "SR_B3": "green", "SR_B4": "red",
    "SR_B5": "nir", "SR_B6": "swir16", "SR_B7": "swir22",
    "ST_B10": "thermal", "QA_PIXEL": "qa_pixel",
    # Generic descriptions some tools embed
    "BLUE": "blue", "GREEN": "green", "RED": "red", "NIR": "nir",
    "SWIR": "swir16", "SWIR1": "swir16", "SWIR2": "swir22",
    "THERMAL": "thermal", "LST": "thermal", "REDEDGE": "rededge1",
}

_FILENAME_TOKEN = re.compile(
    r"(?:^|[_\-.])(B0[1-9]|B1[0-2]|B8A|SCL|SR_B[1-7]|ST_B10|QA_PIXEL)(?:[_\-.]|$)",
    re.IGNORECASE,
)


def _identify_bands(src: rasterio.DatasetReader, filename: str
                    ) -> tuple[dict[str, int], dict[int, str]]:
    """Return (semantic name -> 0-based stack index, unresolved labels).

    Tier 1: embedded band descriptions / colour interpretation.
    Tier 2: filename token (single-band files only — a token can't disambiguate
            bands inside a stack).
    Tier 3: leave unresolved; the frontend offers a manual mapping dialog.
    """
    bands: dict[str, int] = {}
    unresolved: dict[int, str] = {}

    for i in range(src.count):
        desc = (src.descriptions[i] or "").strip()
        token = desc.upper().replace(" ", "_")
        if token in TOKEN_MAP:
            bands[TOKEN_MAP[token]] = i
            continue
        ci = src.colorinterp[i] if src.colorinterp else None
        if ci in (ColorInterp.red, ColorInterp.green, ColorInterp.blue,
                  ColorInterp.alpha):
            bands[ci.name] = i
            continue
        # GDAL marks band 1 of any undescribed multiband file as "gray";
        # only trust it for true single-band images (grayscale photos).
        if ci == ColorInterp.gray and src.count == 1:
            bands["gray"] = i
            continue
        if src.count == 1:
            m = _FILENAME_TOKEN.search(Path(filename).stem)
            if m and m.group(1).upper() in TOKEN_MAP:
                bands[TOKEN_MAP[m.group(1).upper()]] = i
                continue
            # real single-band thermal downloads: recognise by filename keyword
            if re.search(r"thermal|lwir|tir|lst|st_b10|_b10\b",
                         Path(filename).stem, re.IGNORECASE):
                bands["thermal"] = i
                continue
        unresolved[i] = desc if desc else f"band_{i + 1}?"

    return bands, unresolved


def load(path: Path, band_map: dict[str, int] | None = None) -> tuple[np.ndarray, dict[str, Any]]:
    """Read a GeoTIFF into a float32 stack (bands, H, W; nodata -> NaN) + profile.

    band_map: optional user-supplied {semantic_name: 0-based index} overriding /
    supplementing detection (the tier-3 manual dialog posts this).
    """
    with rasterio.open(path) as src:
        raw = src.read()
        bands, unresolved_by_idx = _identify_bands(src, path.name)
        if band_map:
            for name, idx in band_map.items():
                if 0 <= idx < src.count:
                    bands[name] = idx
                    unresolved_by_idx.pop(idx, None)
        unresolved = list(unresolved_by_idx.values())

        stack = raw.astype(np.float32)
        valid = np.ones(stack.shape, dtype=bool)
        if src.nodata is not None:
            valid &= raw != src.nodata
        if "alpha" in bands:  # e.g. RGBA PNG: alpha 0 = transparent = nodata
            valid &= raw[bands["alpha"]] > 0
        stack[~valid] = np.nan

        has_geo = src.crs is not None and src.transform is not None
        res = (abs(src.transform.a) + abs(src.transform.e)) / 2 if has_geo else None

        cloud_mask: np.ndarray | None = None
        if "scl" in bands:
            scl = raw[bands["scl"]]
            cloud_mask = np.isin(scl, CLOUD_SCL_CLASSES)

        profile: dict[str, Any] = {
            "bands": bands,
            "resolution_m": round(float(res), 2) if res else None,
            "has_geo": has_geo,
            "is_pair": False,
            "crs": str(src.crs) if src.crs else None,
            "bounds": list(src.bounds) if has_geo else None,
            "transform": src.transform,
            "nodata": src.nodata,
            "cloud_mask": cloud_mask,
            "unresolved": unresolved,
            "width": src.width,
            "height": src.height,
            "dtype": str(raw.dtype),
            "filename": path.name,
        }
    return stack, profile


def profile_for_api(profile: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe subset of the capability profile (drops arrays/transform)."""
    cloud = profile.get("cloud_mask")
    total = profile["width"] * profile["height"]
    out = {k: profile[k] for k in
           ("bands", "resolution_m", "has_geo", "is_pair", "crs", "bounds",
            "unresolved", "width", "height", "dtype", "filename")}
    out["cloud_pct"] = round(float(cloud.sum()) / total * 100, 2) if cloud is not None else None
    if "profile_b" in profile:
        out["second_image"] = profile_for_api(profile["profile_b"])
    return out
