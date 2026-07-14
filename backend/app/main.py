"""FastAPI app. Phase 0: stub /analyze echoes a raster profile; /results serves stored JSON."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import rasterio
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)

app = FastAPI(title="Satellite Image Analysis POC")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


@app.get("/")
def root() -> dict:
    return {"service": "satellite-analysis-poc", "phase": 0}


@app.post("/analyze")
async def analyze(files: list[UploadFile] = File(...)) -> dict:
    run_id = uuid.uuid4().hex[:12]
    run_dir = RESULTS_DIR / run_id
    run_dir.mkdir(parents=True)

    saved: list[Path] = []
    for i, f in enumerate(files):
        dest = run_dir / f"input_{i}.tif"
        dest.write_bytes(await f.read())
        saved.append(dest)

    try:
        with rasterio.open(saved[0]) as src:
            profile = {
                "band_count": src.count,
                "dtype": src.dtypes[0],
                "width": src.width,
                "height": src.height,
                "crs": str(src.crs) if src.crs else None,
                "band_descriptions": list(src.descriptions),
                "is_pair": len(saved) == 2,
            }
    except rasterio.errors.RasterioIOError as exc:
        raise HTTPException(status_code=422, detail=f"Unreadable raster: {exc}") from exc

    result = {"id": run_id, "profile": profile}
    (run_dir / "results.json").write_text(json.dumps(result, indent=2))
    return result


@app.get("/results/{run_id}")
def get_results(run_id: str) -> dict:
    path = RESULTS_DIR / run_id / "results.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="unknown result id")
    return json.loads(path.read_text())
