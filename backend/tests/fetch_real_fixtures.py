"""Fetch small real Sentinel-2 L2A crops from the AWS Open Data bucket.

Data: Copernicus Sentinel-2 (ESA), free and open licence, served as COGs from
s3://sentinel-cogs (https://registry.opendata.aws/sentinel-2-l2a-cogs/).
Discovery via the public Earth Search STAC API (Element 84), no auth needed.

Downloads windowed crops only (~a few MB, never whole scenes). Unit tests do
NOT depend on these files; they exercise the end-to-end demo path.

Usage: python tests/fetch_real_fixtures.py
Writes: tests/fixtures/real_s2_agri.tif (+ real_s2_agri_later.tif)
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window, transform as window_transform

FIXTURES = Path(__file__).resolve().parent / "fixtures"
STAC = "https://earth-search.aws.element84.com/v1/search"

# Farmland near Ludhiana, Punjab, India — strong crop cycle for change demos.
LON, LAT = 75.65, 30.75
CROP_PX = 512  # 512 x 512 @ 10 m = ~5 km square

# asset key in earth-search -> (band description we embed, native res m)
ASSETS = [
    ("blue", "B02", 10), ("green", "B03", 10), ("red", "B04", 10),
    ("nir", "B08", 10), ("swir16", "B11", 20), ("swir22", "B12", 20),
    ("scl", "SCL", 20),
]


def stac_best_item(datetime_range: str) -> dict:
    body = {
        "collections": ["sentinel-2-l2a"],
        "intersects": {"type": "Point", "coordinates": [LON, LAT]},
        "datetime": datetime_range,
        "query": {"eo:cloud_cover": {"lt": 5}},
        "limit": 1,
        "sortby": [{"field": "properties.eo:cloud_cover", "direction": "asc"}],
    }
    req = urllib.request.Request(
        STAC, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        items = json.loads(resp.read())["features"]
    if not items:
        raise RuntimeError(f"no Sentinel-2 items for {datetime_range}")
    return items[0]


def fetch_crop(item: dict, out_path: Path) -> None:
    hrefs = {key: item["assets"][key]["href"] for key, _, _ in ASSETS}

    # Window centred on the AOI point, computed on the 10 m red band grid.
    with rasterio.open(hrefs["red"]) as ref:
        row, col = ref.index(*_aoi_in(ref.crs))
        win10 = Window(col - CROP_PX // 2, row - CROP_PX // 2, CROP_PX, CROP_PX)
        out_transform = window_transform(win10, ref.transform)
        crs = ref.crs

    data: dict[str, np.ndarray] = {}
    for key, desc, res in ASSETS:
        with rasterio.open(hrefs[key]) as src:
            scale = res // 10
            win = Window(win10.col_off / scale, win10.row_off / scale,
                         CROP_PX / scale, CROP_PX / scale)
            resampling = Resampling.nearest if key == "scl" else Resampling.bilinear
            data[desc] = src.read(1, window=win, out_shape=(CROP_PX, CROP_PX),
                                  resampling=resampling)

    with rasterio.open(
        out_path, "w", driver="GTiff", height=CROP_PX, width=CROP_PX,
        count=len(ASSETS), dtype="uint16", crs=crs, transform=out_transform,
        nodata=0, compress="deflate",
    ) as dst:
        for i, (_, desc, _) in enumerate(ASSETS, start=1):
            dst.write(data[desc].astype(np.uint16), i)
            dst.set_band_description(i, desc)
    print(f"wrote {out_path} ({out_path.stat().st_size / 1e6:.1f} MB) "
          f"from {item['id']} {item['properties']['datetime'][:10]} "
          f"cloud={item['properties']['eo:cloud_cover']:.1f}%")


def _aoi_in(crs) -> tuple[float, float]:
    from rasterio.warp import transform as warp_transform
    xs, ys = warp_transform("EPSG:4326", crs, [LON], [LAT])
    return xs[0], ys[0]


def main() -> None:
    FIXTURES.mkdir(exist_ok=True)
    # green wheat season vs post-harvest — big NDVI change between the two
    fetch_crop(stac_best_item("2025-02-01T00:00:00Z/2025-03-10T23:59:59Z"),
               FIXTURES / "real_s2_agri.tif")
    fetch_crop(stac_best_item("2025-05-01T00:00:00Z/2025-06-10T23:59:59Z"),
               FIXTURES / "real_s2_agri_later.tif")


if __name__ == "__main__":
    main()
