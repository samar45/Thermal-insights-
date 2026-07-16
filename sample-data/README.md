# Sample GeoTIFFs for testing

Ready-to-upload test images (drag any of these into the app's **Upload** tab):

| File | What it is | Good for |
|---|---|---|
| `delhi_thermal_landsat.tif` | Landsat 8/9 crop of Delhi (optical + ST_B10 thermal) | Surface temperature, urban heat island, hotspots |
| `mumbai_thermal_landsat.tif` | Landsat crop of Mumbai (coastal city) | Sea-vs-city temperature contrast |
| `punjab_farmland_sentinel2_feb2025.tif` | Sentinel-2 L2A crop, Punjab farmland, Feb 2025 (green wheat) | NDVI vegetation, water index |
| `punjab_farmland_sentinel2_may2025.tif` | Same footprint, May 2025 (post-harvest) | Upload **both** Punjab files together for change detection |

All bands carry embedded descriptions (`SR_B4`, `ST_B10`, `B04`, `B08`, `SCL`, …)
so the app identifies them automatically.

## The easiest way to get more: use the app itself

The **"Pick a place on the map"** tab searches free satellite archives
(Microsoft Planetary Computer for Landsat, AWS Earth Search for Sentinel-2),
downloads only the rectangle you draw, and analyses it — no manual downloads.
Every result also offers the fetched layers as GeoTIFF downloads.

## Where to download GeoTIFFs manually (all free)

- **Copernicus Browser** — https://browser.dataspace.copernicus.eu
  Sentinel-2 imagery. Free account. Search a place, pick a low-cloud date,
  download L2A bands as GeoTIFF (use the "Analytical" download with B02, B03,
  B04, B08, B11, SCL).
- **USGS EarthExplorer** — https://earthexplorer.usgs.gov
  Landsat Collection 2 Level-2 (the `ST_B10` file is the thermal band this
  tool converts to °C). Free account.
- **Refetch scripts in this repo** (no account at all):
  ```
  .venv\Scripts\python.exe backend\tests\fetch_thermal_fixture.py    # Delhi + Mumbai thermal
  .venv\Scripts\python.exe backend\tests\fetch_real_fixtures.py      # Punjab Sentinel-2 pair
  ```

Tip: single-band downloads named like `..._B04.tif` or `..._ST_B10.tif` are
also recognised by filename. Rendered colour PNG/JPG "heat map" pictures are
NOT usable — they contain colours, not measurements.
