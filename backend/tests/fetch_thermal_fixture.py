"""Fetch a real Landsat 8/9 Collection-2 Level-2 crop over a city.

Source: Microsoft Planetary Computer (free, no account). Landsat C2 L2 provides
an atmospherically-corrected **surface temperature** band (ST_B10, MPC asset
`lwir11`) already in Kelvin — no split-window retrieval needed — plus surface
reflectance optical bands. One scene therefore supports the whole demo:
temperature, vegetation (NDVI) and water (MNDWI).

Scaling applied here (so downstream index math is correct):
  optical SR bands: reflectance = DN*0.0000275 - 0.2, rescaled to 0-10000 uint16
  thermal ST_B10 : kept as raw DN uint16 (K = DN*0.00341802 + 149; our thermal
                   analyzer applies this and subtracts 273.15 for Celsius)

Usage: python tests/fetch_thermal_fixture.py
Writes: tests/fixtures/landsat_thermal_real.tif
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.windows import Window, transform as window_transform
from rasterio.warp import transform as warp_transform

FIXTURES = Path(__file__).resolve().parent / "fixtures"
STAC = "https://planetarycomputer.microsoft.com/api/stac/v1/search"
SIGN = "https://planetarycomputer.microsoft.com/api/sas/v1/sign"

CROP_PX = 512               # 512 x 512 @ 30 m = ~15 km square
DATERANGE = "2024-04-15T00:00:00Z/2024-06-05T23:59:59Z"   # pre-monsoon, clear

# name -> (lon, lat, output filename). Each is a distinct thermal story.
CITIES = {
    "delhi": (77.10, 28.62, "landsat_thermal_real.tif"),    # river + farmland fringe
    "mumbai": (72.87, 19.10, "landsat_thermal_mumbai.tif"),  # coastal, sea vs dense city
}

# MPC asset key -> (band description we embed, is_thermal)
ASSETS = [
    ("blue", "SR_B2", False), ("green", "SR_B3", False), ("red", "SR_B4", False),
    ("nir08", "SR_B5", False), ("swir16", "SR_B6", False),
    ("lwir11", "ST_B10", True),
]


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read())


def best_item(lon: float, lat: float) -> dict:
    body = {
        "collections": ["landsat-c2-l2"],
        "intersects": {"type": "Point", "coordinates": [lon, lat]},
        "datetime": DATERANGE,
        "query": {"eo:cloud_cover": {"lt": 8},
                  "platform": {"in": ["landsat-8", "landsat-9"]}},
        "sortby": [{"field": "properties.eo:cloud_cover", "direction": "asc"}],
        "limit": 1,
    }
    req = urllib.request.Request(
        STAC, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.loads(r.read())["features"]
    if not items:
        raise RuntimeError("no Landsat scene matched")
    return items[0]


def sign(href: str) -> str:
    return _get_json(f"{SIGN}?href={urllib.parse.quote(href, safe='')}")["href"]


def fetch(lon: float, lat: float, filename: str) -> None:
    item = best_item(lon, lat)
    hrefs = {key: sign(item["assets"][key]["href"]) for key, _, _ in ASSETS}

    with rasterio.open(hrefs["red"]) as ref:
        xs, ys = warp_transform("EPSG:4326", ref.crs, [lon], [lat])
        row, col = ref.index(xs[0], ys[0])
        win = Window(col - CROP_PX // 2, row - CROP_PX // 2, CROP_PX, CROP_PX)
        out_transform = window_transform(win, ref.transform)
        crs = ref.crs

    out = FIXTURES / filename
    with rasterio.open(
        out, "w", driver="GTiff", height=CROP_PX, width=CROP_PX,
        count=len(ASSETS), dtype="uint16", crs=crs, transform=out_transform,
        nodata=0, compress="deflate",
    ) as dst:
        for i, (key, desc, is_thermal) in enumerate(ASSETS, start=1):
            with rasterio.open(hrefs[key]) as src:
                arr = src.read(1, window=win).astype(np.float64)
            if is_thermal:
                band = np.clip(arr, 0, 65535).astype(np.uint16)  # raw ST DN
            else:  # SR DN -> reflectance -> 0..10000
                refl = arr * 0.0000275 - 0.2
                band = np.clip(refl * 10000, 0, 10000).astype(np.uint16)
            dst.write(band, i)
            dst.set_band_description(i, desc)

    # quick sanity: convert the thermal band to Celsius and print the range
    with rasterio.open(out) as f:
        st = f.read(6).astype(np.float64)
    valid = st > 0
    k = st[valid] * 0.00341802 + 149.0
    c = k - 273.15
    print(f"wrote {out} ({out.stat().st_size/1e6:.1f} MB) from {item['id']} "
          f"{item['properties']['datetime'][:10]} "
          f"cloud={item['properties']['eo:cloud_cover']:.1f}%")
    print(f"land surface temperature: {c.min():.1f} to {c.max():.1f} °C "
          f"(mean {c.mean():.1f})")


def main() -> None:
    import sys
    FIXTURES.mkdir(exist_ok=True)
    names = sys.argv[1:] or list(CITIES)
    for name in names:
        lon, lat, filename = CITIES[name]
        print(f"[{name}] ...")
        fetch(lon, lat, filename)


if __name__ == "__main__":
    main()
