# CLAUDE.md — Satellite Image Analysis POC

You are building a proof-of-concept web tool: a user uploads a satellite image (or a before/after pair), the tool inspects which spectral bands and resolution it contains, runs every analysis that data supports, and returns rendered map layers + statistics + an auto-generated plain-language report. No human analyst in the loop. Full design rationale lives in `docs/architecture.md` — read it before Phase 1 and whenever a design question arises. Architecture doc wins over guesses; this file wins over the architecture doc if they conflict on process.

## Model and delegation policy

- The **main session runs Claude Fable 5** (`claude-fable-5`). Start sessions with `claude --model claude-fable-5` or set it via `/model`. Fable handles ALL of: task planning, architectural decisions, breaking phases into subtasks, reviewing subagent output, integration, and anything ambiguous or cross-cutting.
- **Delegate easy, well-scoped tasks to Opus 4.8 subagents** (`claude-opus-4-8`): writing a single analyzer module against the defined contract, unit tests, colormap/rendering utilities, boilerplate (FastAPI routes, Dockerfile, fixtures), docs. Rule of thumb: if the task fits in one file with a clear contract and acceptance test, it goes to an Opus 4.8 subagent; if it changes an interface, touches ≥3 files, or requires a judgment call, Fable does it in the main thread.
- Subagent definitions live in `.claude/agents/` (create them in Phase 0):
  - `implementer.md` — `model: claude-opus-4-8`, tools: Read, Write, Edit, Bash, Glob, Grep. Description: "Implements a single well-scoped module, function, or test file against a contract provided in the prompt. Use PROACTIVELY for isolated implementation tasks."
  - `test-writer.md` — `model: claude-opus-4-8`, tools: Read, Write, Edit, Bash, Glob, Grep. Description: "Writes pytest unit tests for a specified module using fixtures in tests/fixtures/."
  - `reviewer.md` — `model: claude-fable-5`, tools: Read, Grep, Glob, Bash (read-only intent; no Write/Edit). Description: "Reviews a diff for correctness against the analyzer contract, raster-safety pitfalls (nodata, dtype, division by zero), and the conventions in CLAUDE.md. Reports issues by severity; does not modify files."
- Workflow per phase: Fable plans → dispatches independent subtasks to `implementer` (parallel when files don't overlap) → `reviewer` checks the diff → Fable integrates, runs the phase acceptance test, commits.
- When delegating, restate any context the subagent needs in the prompt (contracts, file paths, fixture names) — do not assume it has read this file's history.

## Tech stack

Python 3.11+, FastAPI backend, rasterio + NumPy for raster work, scikit-learn for clustering/anomaly, matplotlib (Agg) or PIL for rendering colormapped PNGs. Frontend: single React app (Vite) with a simple layer viewer — Leaflet with image overlays is fine; no tiling server. Report narration: Anthropic API (`claude-sonnet-4-6`, temperature 0) behind a `Narrator` interface with an offline template fallback so the demo never depends on network. Docker compose for one-command startup. Install Python deps with `pip install --break-system-packages` inside the container image or a venv locally.

## Repo layout

```
backend/
  app/main.py            # FastAPI app, routes: POST /analyze, GET /results/{id}
  app/ingest.py          # file parsing, band identification, capability profile
  app/router.py          # capability router: dispatch to analyzers, record skips
  app/analyzers/         # one module per analyzer (contract below)
    indices.py           # NDVI, NDWI/MNDWI, NDBI, NBR, EVI
    thermal.py           # LST render + hotspot flags (percentile threshold)
    cluster.py           # k-means land cover + auto class labelling
    anomaly.py           # z-score / IsolationForest block anomalies
    change.py            # two-date index differencing + change clusters
  app/insight/rules.py   # thresholds + templates -> structured findings
  app/insight/narrator.py# LLM narration + offline template fallback
  app/render.py          # array -> colormapped PNG, legends, stats JSON
  tests/                 # pytest; fixtures in tests/fixtures/
frontend/                # React app: upload, layer toggles, stats, report
docs/architecture.md
docker-compose.yml
```

## Core contracts (do not drift from these)

**Capability profile** (produced by `ingest.py`):
```python
{"bands": {"red": 3, "nir": 7, ...},   # semantic name -> band index; only confirmed bands
 "resolution_m": 10.0, "has_geo": True, "is_pair": False,
 "crs": "EPSG:32643", "bounds": [...], "cloud_mask": ndarray | None,
 "unresolved": ["B11?"]}                # bands we couldn't identify
```
Band identification is three-tier: (1) embedded metadata/band descriptions, (2) filename conventions (Sentinel-2 `B04`/`B08`/`B8A`/`B11`/`SCL`, Landsat `SR_B4`/`SR_B5`/`ST_B10`), (3) return `unresolved` so the frontend can show a manual band-mapping dialog. Never guess a band identity silently.

**Analyzer contract** (every module in `app/analyzers/`):
```python
REQUIRES = {"bands": ["red", "nir"], "pair": False, "max_resolution_m": None}
def analyze(stack: np.ndarray, profile: dict) -> AnalyzerResult
# AnalyzerResult = {"layers": [{"name", "png_path", "geotiff_path", "legend"}],
#                   "stats": {...}, "findings_input": {...}}
```
The router runs every analyzer whose `REQUIRES` is satisfied and records `{"analyzer": name, "skipped_because": reason}` for the rest — skips are surfaced in the UI, that's a feature.

**Findings** (from `rules.py`): `{"severity": "info|notable|alert", "domain_tags": ["agriculture","environment","security"], "text": str, "numbers": {...}}`. The narrator may rephrase `text` but must never invent numbers not present in `numbers`.

## Raster conventions

- All band math in float32; mask nodata BEFORE computing; use `np.errstate` and guard zero denominators (NDVI = (nir−red)/(nir+red) with denom==0 → nodata).
- Apply the cloud mask (Sentinel-2 SCL classes 3, 8, 9, 10) before stats; report masked percentage.
- Resample mixed-resolution bands to the finest common grid with bilinear (continuous) / nearest (categorical like SCL).
- Stats always computed on valid pixels only; report `valid_pixel_pct` alongside every stat block.
- For change detection: require overlapping footprints, reproject/resample image B onto image A's grid, warn in findings if overlap < 90%.
- Output rasters keep the source CRS and transform; PNGs rendered with fixed, documented colormaps (NDVI: RdYlGn −1..1; thermal: magma; change: diverging RdBu).

## Build phases (commit at each phase boundary; each has an acceptance check)

- **Phase 0 — Scaffold.** Repo layout above, docker-compose, `.claude/agents/` files, CI-less `make test`. Accept: `docker compose up` serves a stub UI and `POST /analyze` echoes a profile for a fixture GeoTIFF.
- **Phase 1 — Ingest + true colour.** Band inspector (3-tier), capability profile, true-colour render. Accept: uploading the Sentinel-2 fixture returns a correct profile JSON and a true-colour PNG.
- **Phase 2 — Indices + rules.** `indices.py`, `thermal.py` (if thermal fixture available), `rules.py`, stats. Accept: NDVI layer + stats + at least one templated finding for the agri fixture; NDVI values verified against hand-computed values on a 5×5 crop in tests.
- **Phase 3 — Clustering + anomaly.** Accept: 4-class land-cover PNG with auto labels; anomaly layer flags an injected synthetic hot block in a test fixture.
- **Phase 4 — Change detection.** Accept: before/after fixture pair produces change map, changed-area %, and top-3 change clusters with pixel coordinates.
- **Phase 5 — Narration + report.** `narrator.py` with offline fallback; report view + markdown export in UI; domain lens parameter (agriculture/environment/security) selects finding emphasis. Accept: full report generates with network disabled (fallback path) and with the API (if key present).
- **Phase 6 — Polish.** Skip-reasons in UI, legends, GeoTIFF/PNG/report export, README with demo script.

Do NOT build: live data fetching, auth, multi-tenancy, VLM object detection (post-POC module — leave a `DataSource`-style seam only), model training.

## Test data

Place fixtures in `tests/fixtures/` (small crops, < 20 MB each): `s2_agri.tif` (Sentinel-2 L2A crop with B02/B03/B04/B08/B11/SCL over farmland), `s2_agri_later.tif` (same footprint, later date), `synthetic_anomaly.tif` (generated in a fixture script). If real fixtures are missing, generate synthetic multiband GeoTIFFs with rasterio in `tests/make_fixtures.py` so tests never depend on downloads — the developer will drop in real Sentinel crops manually.

## Conventions

- Type hints everywhere; pydantic models for API schemas; no bare `except`.
- Every analyzer gets a unit test against a hand-verifiable small array before integration.
- Keep functions small; no analyzer imports another analyzer — shared helpers go in `render.py` or a `common.py`.
- Never commit fixtures over 20 MB or any API keys; Anthropic key comes from `ANTHROPIC_API_KEY` env var.
- Commit messages: `phase-N: <what>`; one logical change per commit.
- When something in the architecture doc is ambiguous, Fable decides in the main thread and records the decision in `docs/decisions.md` (one line per decision).
