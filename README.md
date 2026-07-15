# Satellite Insight — automated satellite image analysis (POC)

Upload a satellite image (or a before/after pair). The tool inspects which
spectral bands it contains, runs **every analysis the data supports**, and
returns rendered map layers, statistics, structured findings, and a
plain-language report. No analyst in the loop; anything that can't run is
listed with the reason.

## What it analyses

| Capability | Method | Needs |
|---|---|---|
| Vegetation / water / built-up / burn indices | NDVI, EVI, NDWI, MNDWI, NDBI, NBR | red + NIR (more bands → more indices) |
| Surface temperature + hotspots | unit auto-detection, 95th-percentile flags | thermal band |
| Surface water bodies | Otsu auto-threshold + connected components | green + (SWIR or NIR) |
| Land cover map | k-means clustering, auto-labelled from spectra | ≥ 2 reflectance bands |
| Unusual areas | IsolationForest (16×16 blocks) + RX detector (pixels) | any bands |
| Change detection | ΔNDVI + CVA magnitude + water/veg transitions (flood, drawdown, clearing, greening) | before/after pair |
| Burn severity | dNBR with USGS-style classes, clearing-vs-fire gating | pair with NIR + SWIR2.2 |
| Findings & report | rule thresholds → severity-ranked findings → markdown report (offline template; optional Claude narration via `ANTHROPIC_API_KEY`) | — |

## Quickstart (local)

```bash
# backend (Python 3.11+)
python -m venv .venv
.venv/Scripts/pip install -r backend/requirements.txt     # Windows
cd backend && python tests/make_fixtures.py                # synthetic demo data
python tests/fetch_real_fixtures.py                        # optional: real Sentinel-2 crops (free, AWS open data)
uvicorn app.main:app --port 8000 --app-dir .

# frontend
cd frontend && npm install && npm run dev                  # http://localhost:5173
```

Or `docker compose up` (backend :8000, frontend :5173).

Tests: `cd backend && python -m pytest tests -q` (58 tests, no network needed).

## Demo script (5 minutes, non-technical audience)

1. Open http://localhost:5173 — point out the promise: *image in, insight out*.
2. Click **🌾 Real farmland** — a genuine Sentinel-2 scene of Punjab analyses
   in seconds. Walk through the findings cards, then the maps: *Satellite
   view* → *Vegetation health* → *Land cover map* (click one, use the blend
   slider over the satellite view).
3. Click **🔁 Before/after pair** — the February vs May comparison. Show the
   alert ("55% changed"), *Vegetation change* map (red = harvested fields),
   and the flooding/burn findings on the synthetic pair if asked.
4. Click **⬇ Download report** — the deliverable a stakeholder receives.
5. Drop in any JPG photo — show it still works and honestly lists what it
   *couldn't* do. That transparency is the capability router working.

## Architecture

`docs/architecture.md` for design; `docs/decisions.md` for the decision log.
Backend: FastAPI + rasterio + scikit-learn. Frontend: React + Vite.
Analyzers are one module each under `backend/app/analyzers/` sharing a single
contract, so new methods drop in without touching the router.

Data credits: Copernicus Sentinel-2 via the AWS Open Data registry
(`sentinel-cogs`), free and open licence.
