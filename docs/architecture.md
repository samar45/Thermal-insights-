# Architecture — Satellite Image Analysis POC

(Reconstructed: this doc was referenced by CLAUDE.md but absent from the repo; it records the
design as built. CLAUDE.md wins on process; this doc explains structure and rationale.)

## Flow

```
upload (1 or 2 GeoTIFFs)
   └─ ingest.py    → capability profile {bands, resolution, geo, pair, cloud_mask, unresolved}
   └─ router.py    → run every analyzer whose REQUIRES is satisfied; record skips
        ├─ analyzers/indices.py   NDVI, NDWI/MNDWI, NDBI, NBR, EVI
        ├─ analyzers/thermal.py   LST render + percentile hotspots
        ├─ analyzers/cluster.py   k-means land cover + auto labels
        ├─ analyzers/anomaly.py   z-score / IsolationForest block anomalies
        └─ analyzers/change.py    two-date index differencing (pair only)
   └─ insight/rules.py    → structured findings (severity, domain tags, numbers)
   └─ insight/narrator.py → LLM narration (claude-sonnet-4-6, temp 0) or offline template
   └─ render.py           → colormapped PNGs + legends + stats JSON
results stored under backend/results/{id}/ ; frontend polls GET /results/{id}
```

## Key decisions

- **Synchronous analysis** in POST /analyze — POC inputs are small crops (< 20 MB); no queue.
- **Capability routing, not user selection**: the tool runs everything the data supports and
  surfaces skips with reasons. A skip is a feature, not an error.
- **No tiling server**: layers are whole-image PNGs overlaid in Leaflet with image bounds.
- **Pair handling**: when two files are uploaded, image A is primary; ingest attaches
  `stack_b` / `profile_b` onto the profile so `change.py` keeps the standard
  `analyze(stack, profile)` signature.
- **Narrator isolation**: `Narrator` interface with offline template fallback so demos never
  depend on network; LLM may rephrase finding text but never invent numbers.
- **Post-POC seam**: VLM object detection would plug in as another analyzer module; live data
  fetching would plug in behind a `DataSource` interface in ingest. Neither is built.

## API

- `POST /analyze` — multipart: `files` (1 or 2 GeoTIFFs), optional `lens`
  (agriculture|environment|security), optional `band_map` JSON (manual mapping for
  `unresolved` bands). Returns full results JSON including `id`.
- `GET /results/{id}` — results JSON; rendered artifacts served from `/results/{id}/...`.
