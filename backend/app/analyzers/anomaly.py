"""Block anomaly detection: IsolationForest over per-block band statistics,
with a z-score fallback when the scene has too few blocks for a forest.
"""
from __future__ import annotations

import numpy as np
from sklearn.ensemble import IsolationForest

from app.common import band, valid_mask
from app.render import categorical_png, classes_legend, colormap_png

REQUIRES = {"bands": [], "pair": False, "max_resolution_m": None}

BLOCK = 16                 # pixels per block side
MIN_VALID_FRACTION = 0.5   # blocks with less valid coverage are ignored
MIN_BLOCKS_FOR_FOREST = 64
NON_FEATURE_BANDS = {"scl", "alpha", "qa_pixel"}


def _block_features(stack: np.ndarray, profile: dict
                    ) -> tuple[np.ndarray, np.ndarray, int, int, np.ndarray]:
    """Per-block mean+std of every feature band.

    Returns (features [n_blocks, 2*n_bands], block_valid mask [rows, cols],
    n_rows, n_cols, pixel valid mask [H, W]). Invalid blocks carry NaN
    features. Edge strips (h % BLOCK, w % BLOCK pixels) are not scanned.
    """
    features = [f for f in profile["bands"] if f not in NON_FEATURE_BANDS]
    if len(features) < 1:
        raise ValueError("needs at least 1 identified band for anomaly scan")
    mask = valid_mask(stack, profile)
    h, w = mask.shape
    rows, cols = h // BLOCK, w // BLOCK
    if rows * cols < 4:
        raise ValueError("image too small for block anomaly scan")

    feats = np.full((rows, cols, 2 * len(features)), np.nan, dtype=np.float32)
    block_valid = np.zeros((rows, cols), dtype=bool)
    for r in range(rows):
        for c in range(cols):
            sl = (slice(r * BLOCK, (r + 1) * BLOCK), slice(c * BLOCK, (c + 1) * BLOCK))
            m = mask[sl]
            if m.mean() < MIN_VALID_FRACTION:
                continue
            block_valid[r, c] = True
            for i, f in enumerate(features):
                vals = band(stack, profile, f)[sl][m]
                feats[r, c, 2 * i] = vals.mean()
                feats[r, c, 2 * i + 1] = vals.std()
    return feats.reshape(rows * cols, -1), block_valid, rows, cols, mask


def _scores(flat: np.ndarray, valid_flat: np.ndarray) -> np.ndarray:
    """Anomaly score per block in [0, 1] (higher = more anomalous) + flags."""
    x = flat[valid_flat]
    mu, sigma = x.mean(axis=0), x.std(axis=0)
    sigma[sigma == 0] = 1.0
    xs = (x - mu) / sigma

    scores = np.full(flat.shape[0], np.nan, dtype=np.float32)
    if len(x) >= MIN_BLOCKS_FOR_FOREST:
        forest = IsolationForest(n_estimators=200, random_state=0)
        forest.fit(xs)
        raw = -forest.decision_function(xs)  # higher = more anomalous
        lo, hi = raw.min(), raw.max()
        scores[valid_flat] = (raw - lo) / (hi - lo) if hi > lo else 0.0
    else:  # z-score fallback for tiny scenes
        z = np.abs(xs).max(axis=1)
        scores[valid_flat] = np.clip(z / 6.0, 0, 1)
    return scores


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir = profile["out_dir"]
    flat, block_valid, rows, cols, mask = _block_features(stack, profile)
    valid_flat = block_valid.reshape(-1)
    if valid_flat.sum() < 4:
        raise ValueError("too few valid blocks for anomaly scan")

    scores = _scores(flat, valid_flat).reshape(rows, cols)

    # flag blocks whose score sits far above the block population
    vals = scores[block_valid]
    if float(vals.std()) < 1e-9:
        flagged = np.zeros_like(block_valid)
    else:
        thr = float(vals.mean() + 3 * vals.std())
        flagged = block_valid & (scores >= thr)

    # upsample to pixel grid for rendering
    score_px = np.repeat(np.repeat(scores, BLOCK, 0), BLOCK, 1)
    flag_px = np.repeat(np.repeat(
        np.where(block_valid, flagged.astype(np.float32), np.nan), BLOCK, 0), BLOCK, 1)
    h, w = mask.shape
    score_full = np.full((h, w), np.nan, dtype=np.float32)
    score_full[:score_px.shape[0], :score_px.shape[1]] = score_px
    flag_full = np.full((h, w), np.nan, dtype=np.float32)
    flag_full[:flag_px.shape[0], :flag_px.shape[1]] = flag_px

    score_png = out_dir / "anomaly_score.png"
    colormap_png(score_full, score_png, "viridis", 0.0, 1.0)
    flag_png = out_dir / "anomaly_blocks.png"
    categorical_png(flag_full, flag_png, ["#00000000", "#ff2d00"])

    n_flagged = int(flagged.sum())
    anomaly_pct = round(n_flagged * BLOCK * BLOCK / (h * w) * 100, 2)
    if n_flagged:
        r, c = np.unravel_index(int(np.nanargmax(np.where(flagged, scores, -np.inf))),
                                scores.shape)
        top_rowcol = [int(r * BLOCK + BLOCK // 2), int(c * BLOCK + BLOCK // 2)]
    else:
        top_rowcol = None

    stats = {
        "valid_pixel_pct": round(float(mask.mean()) * 100, 2),
        "valid_block_pct": round(float(valid_flat.sum()) / (rows * cols) * 100, 2),
        "n_blocks": int(rows * cols),
        "n_anomalous_blocks": n_flagged,
        "anomaly_pct": anomaly_pct,
    }
    findings_input = {"anomaly_pct": anomaly_pct,
                      "n_anomalous_blocks": n_flagged,
                      "top_anomaly_rowcol": top_rowcol}
    return {
        "layers": [
            {"name": "Anomaly score", "png_path": score_png.name,
             "geotiff_path": None,
             "legend": {"type": "gradient", "label": "Block anomaly score",
                        "cmap": "viridis", "vmin": 0.0, "vmax": 1.0},
             "stats": stats},
            {"name": "Anomalous blocks", "png_path": flag_png.name,
             "geotiff_path": None,
             "legend": classes_legend("Anomalous blocks", [
                 ("#ff2d00", f"{n_flagged} flagged block(s)")]),
             "stats": stats},
        ],
        "stats": stats,
        "findings_input": findings_input,
    }
