"""Generate synthetic satellite fixtures so tests never depend on downloads.

Scenes are Sentinel-2 L2A-like: surface reflectance 0-10000 (uint16), 10 m grid,
band descriptions embedded (B02/B03/B04/B08/B11/SCL) so the 3-tier band
inspector resolves them from metadata. Real Sentinel crops can be dropped into
tests/fixtures/ manually and are fetched separately by fetch_real_fixtures.py.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SIZE = 192
NODATA = 0

# Region slices of the synthetic agri scene (rows, cols)
WATER = (slice(0, 48), slice(0, 48))
URBAN = (slice(0, 64), slice(128, 192))
CROP_HEALTHY = (slice(64, 192), slice(0, 48))
CROP_TO_HARVEST = (slice(64, 192), slice(48, 96))   # becomes bare in the later scene
CROP_MODERATE = (slice(64, 192), slice(96, 192))
CLOUD = (slice(150, 180), slice(150, 180))
NODATA_CORNER = (slice(0, 16), slice(176, 192))
# later-scene events
BURN_BLOCK = (slice(96, 144), slice(96, 144))       # crops -> burn scar
FLOOD_BLOCK = (slice(0, 48), slice(48, 72))         # bare -> water (lake grows)

# name -> reflectance per band (Sentinel-2 L2A 0-10000 scale) and SCL class
SURFACES = {
    "water":    {"B02": 800, "B03": 600, "B04": 400, "B08": 200, "B11": 100, "B12": 80, "SCL": 6},
    "veg_high": {"B02": 300, "B03": 500, "B04": 400, "B08": 4000, "B11": 1500, "B12": 800, "SCL": 4},
    "veg_mod":  {"B02": 400, "B03": 700, "B04": 800, "B08": 2400, "B11": 2000, "B12": 1200, "SCL": 4},
    "bare":     {"B02": 900, "B03": 1100, "B04": 1300, "B08": 1800, "B11": 2600, "B12": 2200, "SCL": 5},
    "urban":    {"B02": 1500, "B03": 1600, "B04": 1700, "B08": 1900, "B11": 2400, "B12": 2000, "SCL": 5},
    "cloud":    {"B02": 6000, "B03": 6000, "B04": 6000, "B08": 6000, "B11": 6000, "B12": 5500, "SCL": 9},
    # char + ash: very low NIR, very high SWIR2.2 -> NBR collapses
    "burned":   {"B02": 400, "B03": 450, "B04": 500, "B08": 500, "B11": 2800, "B12": 3200, "SCL": 5},
}
S2_BANDS = ["B02", "B03", "B04", "B08", "B11", "B12", "SCL"]


def write_tif(path: Path, bands: dict[str, np.ndarray], resolution_m: float = 10.0,
              crs: str = "EPSG:32643", nodata: float | None = NODATA) -> None:
    names = list(bands)
    first = bands[names[0]]
    with rasterio.open(
        path, "w", driver="GTiff",
        height=first.shape[0], width=first.shape[1], count=len(names),
        dtype=first.dtype, crs=crs, nodata=nodata,
        transform=from_origin(500000, 2000000, resolution_m, resolution_m),
    ) as dst:
        for i, name in enumerate(names, start=1):
            dst.write(bands[name], i)
            dst.set_band_description(i, name)


def _paint(bands: dict[str, np.ndarray], region: tuple[slice, slice],
           surface: str, rng: np.random.Generator) -> None:
    spec = SURFACES[surface]
    n = bands["B02"][region].size
    for name in S2_BANDS:
        if name == "SCL":
            bands[name][region] = spec["SCL"]
        else:
            noise = rng.normal(0, 30, n).reshape(bands[name][region].shape)
            bands[name][region] = np.clip(spec[name] + noise, 1, 10000).astype(np.uint16)


def _agri_scene(seed: int = 0) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    bands = {name: np.zeros((SIZE, SIZE), dtype=np.uint16) for name in S2_BANDS}
    _paint(bands, (slice(None), slice(None)), "bare", rng)
    _paint(bands, WATER, "water", rng)
    _paint(bands, URBAN, "urban", rng)
    _paint(bands, CROP_HEALTHY, "veg_high", rng)
    _paint(bands, CROP_TO_HARVEST, "veg_high", rng)
    _paint(bands, CROP_MODERATE, "veg_mod", rng)
    _paint(bands, CLOUD, "cloud", rng)
    for name in S2_BANDS:
        bands[name][NODATA_CORNER] = NODATA
    return bands


def make_s2_agri(path: Path) -> None:
    write_tif(path, _agri_scene(seed=0))


def make_s2_agri_later(path: Path) -> None:
    """Same footprint, later date: harvest, a burn scar, and a flood."""
    bands = _agri_scene(seed=1)
    rng = np.random.default_rng(2)
    _paint(bands, CROP_TO_HARVEST, "bare", rng)
    _paint(bands, BURN_BLOCK, "burned", rng)
    _paint(bands, FLOOD_BLOCK, "water", rng)
    bands["SCL"][CLOUD] = 4  # previous cloud gone
    _paint(bands, CLOUD, "veg_mod", rng)
    for name in S2_BANDS:
        bands[name][NODATA_CORNER] = NODATA
    write_tif(path, bands)


ANOMALY_BLOCK = (slice(80, 96), slice(80, 96))


def make_synthetic_anomaly(path: Path) -> None:
    """Quiet bare-soil scene with one strongly deviant block for anomaly tests."""
    rng = np.random.default_rng(3)
    bands = {name: np.zeros((SIZE, SIZE), dtype=np.uint16) for name in S2_BANDS}
    _paint(bands, (slice(None), slice(None)), "bare", rng)
    for name in ["B02", "B03", "B04", "B08", "B11", "B12"]:
        bands[name][ANOMALY_BLOCK] = 9000
    write_tif(path, bands)


def make_landsat_thermal(path: Path) -> None:
    """Landsat C2 L2-like scene: SR_B4/SR_B5 + ST_B10 thermal with a hot block.

    ST_B10 DN -> Kelvin: K = DN * 0.00341802 + 149.
    Background ~296 K; hot block ~317 K at rows 40:60, cols 40:60.
    """
    rng = np.random.default_rng(4)
    size = 128
    sr_b4 = np.clip(rng.normal(1300, 40, (size, size)), 1, 65535).astype(np.uint16)
    sr_b5 = np.clip(rng.normal(2200, 60, (size, size)), 1, 65535).astype(np.uint16)
    st_b10 = np.clip(rng.normal(43000, 150, (size, size)), 1, 65535).astype(np.uint16)
    st_b10[40:60, 40:60] = 49150  # ~317 K
    write_tif(path, {"SR_B4": sr_b4, "SR_B5": sr_b5, "ST_B10": st_b10},
              resolution_m=30.0)


def main() -> None:
    FIXTURES.mkdir(exist_ok=True)
    make_s2_agri(FIXTURES / "s2_agri.tif")
    make_s2_agri_later(FIXTURES / "s2_agri_later.tif")
    make_synthetic_anomaly(FIXTURES / "synthetic_anomaly.tif")
    make_landsat_thermal(FIXTURES / "landsat_thermal.tif")
    print(f"fixtures written to {FIXTURES}")


if __name__ == "__main__":
    main()
