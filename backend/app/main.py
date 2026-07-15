"""FastAPI app: POST /analyze runs ingest + capability-routed analyzers."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

import rasterio
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app import ingest, render, router
from app.insight import narrator, rules
from app.schemas import AnalyzeResponse

RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)
FIXTURES_DIR = Path(__file__).resolve().parent.parent / "tests" / "fixtures"

app = FastAPI(title="Satellite Image Analysis POC")
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)
app.mount("/files", StaticFiles(directory=RESULTS_DIR), name="files")


@app.get("/")
def root() -> dict:
    return {"service": "satellite-analysis-poc"}


@app.get("/samples")
def list_samples() -> dict:
    """Bundled demo images (fixtures) analysable without a file upload."""
    return {"samples": sorted(p.name for p in FIXTURES_DIR.glob("*.tif"))}


@app.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    files: list[UploadFile] = File(default=[]),
    sample: str | None = Form(default=None),
    lens: str | None = Form(default=None),
    band_map: str | None = Form(default=None),
) -> AnalyzeResponse:
    if lens and lens not in rules.LENSES:
        raise HTTPException(status_code=422,
                            detail=f"lens must be one of {rules.LENSES}")
    mapping = json.loads(band_map) if band_map else None

    run_id = uuid.uuid4().hex[:12]
    run_dir = RESULTS_DIR / run_id
    run_dir.mkdir(parents=True)

    saved: list[Path] = []
    if sample:
        for i, name in enumerate([s.strip() for s in sample.split(",")][:2]):
            src = FIXTURES_DIR / Path(name).name  # no path traversal
            if src.suffix.lower() != ".tif" or not src.exists():
                raise HTTPException(status_code=404, detail=f"unknown sample {name}")
            dest = run_dir / f"input_{i}.tif"
            dest.write_bytes(src.read_bytes())
            saved.append(dest)
    else:
        for i, f in enumerate(files):
            suffix = Path(f.filename or "").suffix.lower() or ".tif"
            dest = run_dir / f"input_{i}{suffix}"
            dest.write_bytes(await f.read())
            saved.append(dest)
    if not 1 <= len(saved) <= 2:
        raise HTTPException(status_code=422,
                            detail="upload 1 image or a before/after pair")

    try:
        stack, profile = ingest.load(saved[0], band_map=mapping)
        if len(saved) == 2:
            stack_b, profile_b = ingest.load(saved[1], band_map=mapping)
            profile["is_pair"] = True
            profile["stack_b"] = stack_b
            profile["profile_b"] = profile_b
    except rasterio.errors.RasterioIOError as exc:
        raise HTTPException(status_code=422, detail=f"Unreadable raster: {exc}") from exc

    layers: list[dict] = []
    tc = render.true_color(stack, profile, run_dir)
    if tc:
        tc["analyzer"] = "true_color"
        layers.append(tc)

    more_layers, skips, findings_inputs = router.run_all(stack, profile, run_dir)
    layers.extend(more_layers)

    for layer in layers:
        for key in ("png_path", "geotiff_path"):
            if layer.get(key):
                layer[key] = f"/files/{run_id}/{layer[key]}"

    api_profile = ingest.profile_for_api(profile)
    findings = rules.generate(findings_inputs, api_profile, lens=lens)
    report_md, source = narrator.narrate(api_profile, findings, layers, skips,
                                         lens=lens)

    response = AnalyzeResponse(
        id=run_id,
        profile=api_profile,
        layers=layers,
        skips=skips,
        findings=findings,
        report_markdown=report_md,
        narration_source=source,
    )
    (run_dir / "results.json").write_text(response.model_dump_json(indent=2),
                                          encoding="utf-8")
    (run_dir / "report.md").write_text(report_md, encoding="utf-8")
    return response


@app.get("/results/{run_id}", response_model=AnalyzeResponse)
def get_results(run_id: str) -> AnalyzeResponse:
    path = RESULTS_DIR / run_id / "results.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail="unknown result id")
    return AnalyzeResponse(**json.loads(path.read_text(encoding="utf-8")))
