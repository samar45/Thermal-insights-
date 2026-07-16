# STATUS — where this project is right now

_Read this first to resume work in a fresh chat (cheap context)._

## What it is
A web tool: upload a satellite image (or a before/after pair) → it detects which
bands the image has, runs the analyses that data supports, and returns maps +
measurements + a plain-language report. **Thermal is the hero feature.**

## The features we actually ship (kept deliberately small)
1. **Thermal / Land Surface Temperature** — real °C, Peak/Mean/95th-percentile
   tiles, **Urban Heat Island** signal, hotspot map. (`analyzers/thermal.py`)
2. **Vegetation + water** — NDVI + one water index (MNDWI/NDWI); plain JPG/RGB
   images fall back to **VARI** visible-light greenness. (`analyzers/indices.py`)
3. **Before/after change** — ΔNDVI change map + % changed. (`analyzers/change.py`)
4. **Pick-on-map data fetch** (added 2026-07-16) — Leaflet map with Nominatim
   place search, drag-a-rectangle ROI, product presets (Heat map / Vegetation &
   water / Change), STAC scene list with cloud %, then windowed COG reads fetch
   ONLY the rectangle (few MB) and feed the normal pipeline. Free keyless
   sources: Microsoft Planetary Computer (Landsat C2 L2 thermal) and Element 84
   Earth Search (Sentinel-2 L2A). Backend `app/fetch.py` + routes
   `GET /scenes`, `POST /fetch-analyze`; frontend `src/MapExplorer.jsx`.
   Sample GeoTIFFs for manual upload live in `sample-data/` (see its README).

Everything else (k-means land cover, IsolationForest/RX anomaly, water/burn
analyzers, CVA) still exists in the code but is **not run** — the router list in
`app/router.py` is only `["indices", "thermal", "change"]`. They were noisy /
unlabelled on real imagery. To re-enable, add them back to that list.

## Tech
Backend: FastAPI + rasterio + scikit-learn (`backend/`). Frontend: React + Vite
(`frontend/`), professional **light theme**. Narrator: offline markdown template
by default; optional **Gemini** rewrite if `GEMINI_API_KEY` is set
(`app/insight/narrator.py`). No Anthropic key needed.

## Run it
```
.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000 --app-dir backend
cd frontend && npm run dev            # http://localhost:5173
```
IMPORTANT: the backend does NOT auto-reload — restart uvicorn after backend edits
(or add `--reload`). Tests: `cd backend && ..\.venv\Scripts\python -m pytest -q`
(61 tests, no network — /scenes and /fetch-analyze are tested with monkeypatched
fetchers; the live STAC path was verified manually end-to-end on 2026-07-16).
`.claude/launch.json` also has `backend-verify`/`frontend-verify` configs on
ports 8010/5273 (uses `frontend/.env.verify`) so a second instance can run
alongside a dev pair on 8000/5173.

## Demos (one-click buttons, real imagery)
- City heat — Delhi thermal (37–60 °C, UHI +3.1 °C)
- Coastal city — Mumbai thermal
- Farmland — Sentinel-2 optical
- Before / after — Sentinel-2 change pair

Fixtures live in `backend/tests/fixtures/`. Refetch: `python tests/fetch_thermal_fixture.py`
(Landsat via Planetary Computer) and `python tests/fetch_real_fixtures.py` (Sentinel-2).

## Git
- Working branch: **`thermal-hero`** (current, focused product).
- Fallback: tag **`fallback-full-featured`** = the old everything-on version.
  Restore with `git checkout fallback-full-featured`.

## Known limits (say these honestly to a client)
- Temperature needs a **raw thermal GeoTIFF** (e.g. Landsat ST_B10). A rendered
  colour heat-map PNG has no temperature data to read.
- VARI on a non-satellite photo is meaningless — it's a graceful fallback, not a
  headline feature.

## Note on CLAUDE.md
`CLAUDE.md` is the ORIGINAL spec. Parts are now superseded: it still describes
the full 6-phase plan, Fable-5 orchestration, an Anthropic narrator, and all
analyzers as active. The shipped product is the trimmed thermal-hero above with a
Gemini narrator. Treat STATUS.md as current; CLAUDE.md as background.
