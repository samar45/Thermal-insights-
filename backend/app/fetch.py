"""STAC scene discovery + windowed ROI fetch from free public archives.

Two products, both free and keyless:
  thermal — Landsat 8/9 Collection-2 Level-2 via Microsoft Planetary Computer
            (surface temperature ST_B10 in Kelvin DN, plus SR optical bands).
  optical — Sentinel-2 L2A COGs on AWS via the Element 84 Earth Search STAC.

Only the user's rectangle is read (rasterio windowed reads over HTTP on COGs),
never a whole scene. The output GeoTIFF embeds band descriptions that
`ingest.py` recognises tier-1, so it drops straight into the analyze pipeline.

Scaling matches tests/fetch_thermal_fixture.py so downstream maths is correct:
  Landsat SR bands : reflectance = DN*0.0000275 - 0.2, rescaled to 0..10000
  Landsat ST_B10   : raw DN kept (thermal.py applies K = DN*0.00341802 + 149)
  Sentinel-2 bands : raw L2A DN (0..10000 reflectance scale)
"""
from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from affine import Affine
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds
from rasterio.windows import (Window, bounds as window_bounds,
                              from_bounds as window_from_bounds,
                              transform as window_transform)

log = logging.getLogger(__name__)

MPC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
MPC_SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"
EARTH_SEARCH = "https://earth-search.aws.element84.com/v1/search"

MAX_PX = 1024   # output cap per side; bigger rectangles are downsampled
MIN_PX = 24     # reject rectangles smaller than this many native pixels


class FetchError(Exception):
    """User-facing fetch problem (bad area, no scene, upstream failure)."""


# product -> data-source configuration.
# assets: (STAC asset key, band description to embed, kind)
#         kind: "sr" Landsat SR DN, "raw" keep DN, "categorical" nearest-resample
PRODUCTS: dict[str, dict[str, Any]] = {
    "thermal": {
        "stac": MPC_STAC,
        "collection": "landsat-c2-l2",
        "sign": True,
        "query": {"platform": {"in": ["landsat-8", "landsat-9"]}},
        "assets": [
            ("blue", "SR_B2", "sr"), ("green", "SR_B3", "sr"),
            ("red", "SR_B4", "sr"), ("nir08", "SR_B5", "sr"),
            ("swir16", "SR_B6", "sr"), ("lwir11", "ST_B10", "raw"),
        ],
        "reference_asset": "red",
        "preview_asset": "rendered_preview",
    },
    "optical": {
        "stac": EARTH_SEARCH,
        "collection": "sentinel-2-l2a",
        "sign": False,
        "query": {},
        "assets": [
            ("blue", "B02", "raw"), ("green", "B03", "raw"),
            ("red", "B04", "raw"), ("nir", "B08", "raw"),
            ("swir16", "B11", "raw"), ("swir22", "B12", "raw"),
            ("scl", "SCL", "categorical"),
        ],
        "reference_asset": "red",
        "preview_asset": "thumbnail",
    },
}


def _post_stac(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read())
    except Exception as exc:
        raise FetchError(f"satellite catalogue unreachable: {exc}") from exc


def _sign(href: str) -> str:
    url = f"{MPC_SIGN}?href={urllib.parse.quote(href, safe='')}"
    try:
        with urllib.request.urlopen(url, timeout=60) as resp:
            return json.loads(resp.read())["href"]
    except Exception as exc:
        raise FetchError(f"could not authorise data access: {exc}") from exc


def _validate_bbox(bbox: list[float]) -> list[float]:
    if len(bbox) != 4:
        raise FetchError("bbox must be [min_lon, min_lat, max_lon, max_lat]")
    w, s, e, n = bbox
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise FetchError("bbox coordinates out of range or inverted")
    if (e - w) > 2 or (n - s) > 2:
        raise FetchError("selected area too large — draw a rectangle under "
                         "~100 km per side")
    return bbox


def _scene_summary(item: dict, cfg: dict) -> dict:
    props = item["properties"]
    preview = (item.get("assets", {}).get(cfg["preview_asset"]) or {}).get("href")
    return {
        "id": item["id"],
        "datetime": props.get("datetime", ""),
        "cloud_cover": round(float(props.get("eo:cloud_cover", -1)), 1),
        "platform": props.get("platform", ""),
        "preview_url": preview,
    }


def search_scenes(product: str, bbox: list[float], start: str, end: str,
                  max_cloud: float = 40, limit: int = 12) -> list[dict]:
    """List scenes covering the bbox, newest first. start/end: YYYY-MM-DD."""
    if product not in PRODUCTS:
        raise FetchError(f"unknown product {product!r}")
    cfg = PRODUCTS[product]
    _validate_bbox(bbox)
    body = {
        "collections": [cfg["collection"]],
        "bbox": bbox,
        "datetime": f"{start}T00:00:00Z/{end}T23:59:59Z",
        "query": {"eo:cloud_cover": {"lt": max_cloud}, **cfg["query"]},
        "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        "limit": max(1, min(limit, 25)),
    }
    items = _post_stac(cfg["stac"], body).get("features", [])
    return [_scene_summary(it, cfg) for it in items]


def _get_item(product: str, scene_id: str) -> dict:
    cfg = PRODUCTS[product]
    body = {"collections": [cfg["collection"]], "ids": [scene_id], "limit": 1}
    items = _post_stac(cfg["stac"], body).get("features", [])
    if not items:
        raise FetchError(f"scene {scene_id} not found")
    return items[0]


def _clip_to_dataset(win: Window, src: rasterio.DatasetReader) -> Window:
    full = Window(0, 0, src.width, src.height)
    try:
        clipped = win.intersection(full)
    except rasterio.errors.WindowError as exc:
        raise FetchError("selected area does not overlap this scene") from exc
    return clipped.round_offsets(op="floor").round_lengths(op="ceil")


def fetch_roi(product: str, scene_id: str, bbox: list[float],
              out_path: Path) -> dict:
    """Windowed-read the bbox from one scene into a multiband GeoTIFF.

    Returns scene metadata incl. the effective output resolution.
    """
    if product not in PRODUCTS:
        raise FetchError(f"unknown product {product!r}")
    cfg = PRODUCTS[product]
    _validate_bbox(bbox)
    item = _get_item(product, scene_id)
    hrefs: dict[str, str] = {}
    for key, _, _ in cfg["assets"]:
        if key not in item["assets"]:
            raise FetchError(f"scene {scene_id} is missing the {key} band")
        href = item["assets"][key]["href"]
        hrefs[key] = _sign(href) if cfg["sign"] else href

    # Geometry on the reference band's grid; other bands are resampled onto it.
    ref_key = cfg["reference_asset"]
    with rasterio.open(hrefs[ref_key]) as ref:
        rb = transform_bounds("EPSG:4326", ref.crs, *bbox)
        win = _clip_to_dataset(window_from_bounds(*rb, ref.transform), ref)
        if win.width < MIN_PX or win.height < MIN_PX:
            raise FetchError("selected area is too small (or barely overlaps "
                             "the scene) — draw a bigger rectangle")
        scale = max(win.width, win.height) / MAX_PX
        out_w = int(win.width / scale) if scale > 1 else int(win.width)
        out_h = int(win.height / scale) if scale > 1 else int(win.height)
        out_transform = (window_transform(win, ref.transform)
                         * Affine.scale(win.width / out_w, win.height / out_h))
        crs = ref.crs
        # geographic bounds actually covered, for aligning the other bands
        covered = window_bounds(win, ref.transform)

    bands: list[np.ndarray] = []
    for key, _, kind in cfg["assets"]:
        with rasterio.open(hrefs[key]) as src:
            b = (covered if src.crs == crs
                 else transform_bounds(crs, src.crs, *covered))
            w = _clip_to_dataset(window_from_bounds(*b, src.transform), src)
            resampling = (Resampling.nearest if kind == "categorical"
                          else Resampling.bilinear)
            arr = src.read(1, window=w, out_shape=(out_h, out_w),
                           resampling=resampling).astype(np.float64)
        if kind == "sr":  # Landsat SR DN -> reflectance -> 0..10000
            arr = np.clip((arr * 0.0000275 - 0.2) * 10000, 0, 10000)
        bands.append(np.clip(arr, 0, 65535).astype(np.uint16))

    with rasterio.open(
        out_path, "w", driver="GTiff", height=out_h, width=out_w,
        count=len(cfg["assets"]), dtype="uint16", crs=crs,
        transform=out_transform, nodata=0, compress="deflate",
    ) as dst:
        for i, ((_, desc, _), band) in enumerate(zip(cfg["assets"], bands),
                                                 start=1):
            dst.write(band, i)
            dst.set_band_description(i, desc)

    meta = _scene_summary(item, cfg)
    meta["resolution_m"] = round(abs(out_transform.a), 1)
    meta["size_px"] = [out_w, out_h]
    log.info("fetched %s ROI %sx%s px from %s", product, out_w, out_h, scene_id)
    return meta
