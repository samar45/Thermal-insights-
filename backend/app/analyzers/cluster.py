"""K-means land-cover clustering with automatic class labelling.

Clusters every identified reflectance band (categorical/mask bands excluded).
Class labels are derived from each cluster's mean spectral indices when the
bands allow; otherwise classes stay "class N" — never guessed.
"""
from __future__ import annotations

import numpy as np
from sklearn.cluster import KMeans

from app.common import band, valid_mask
from app.render import categorical_png, classes_legend, save_geotiff

REQUIRES = {"bands": [], "pair": False, "max_resolution_m": None}

K = 4
MAX_FIT_SAMPLES = 50_000
# thermal excluded: kelvin scale isn't reflectance and the label rules can't
# read it — thermal structure is anomaly.py's job
NON_FEATURE_BANDS = {"scl", "alpha", "qa_pixel", "thermal"}
PALETTE = ["#4caf50", "#2196f3", "#ff9800", "#9c27b0", "#795548", "#00bcd4"]


def _feature_bands(profile: dict) -> list[str]:
    return [name for name in profile["bands"] if name not in NON_FEATURE_BANDS]


def _label(mean: dict[str, float]) -> str | None:
    """Semantic label from cluster-mean band values; None when undecidable.

    A zero denominator yields None (no evidence), never a fake 0.0 index value.
    """
    def ratio(a: float, b: float) -> float | None:
        return (a - b) / (a + b) if (a + b) != 0 else None

    ndvi = ratio(mean["nir"], mean["red"]) if {"nir", "red"} <= mean.keys() else None
    water = None
    if {"green", "swir16"} <= mean.keys():
        water = ratio(mean["green"], mean["swir16"])
    elif {"green", "nir"} <= mean.keys():
        ndwi = ratio(mean["green"], mean["nir"])
        water = ndwi - 0.15 if ndwi is not None else None  # NDWI needs a margin
    ndbi = ratio(mean["swir16"], mean["nir"]) if {"swir16", "nir"} <= mean.keys() else None

    if water is not None and water > 0:
        return "water"
    if ndvi is None:
        return None
    if ndvi > 0.55:
        return "dense vegetation"
    if ndvi > 0.3:
        return "moderate vegetation / crops"
    if ndbi is not None and ndbi > 0 and ndvi < 0.2:
        return "built-up / impervious"
    if ndvi < 0.2:
        return "bare soil / dry surface"
    return "sparse vegetation"


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir = profile["out_dir"]
    features = _feature_bands(profile)
    if len(features) < 2:
        raise ValueError("needs at least 2 identified reflectance bands to cluster")

    mask = valid_mask(stack, profile)
    if int(mask.sum()) < K * 10:
        raise ValueError("too few valid pixels to cluster")

    x = np.stack([band(stack, profile, f)[mask] for f in features], axis=1)
    mu, sigma = x.mean(axis=0), x.std(axis=0)
    sigma[sigma == 0] = 1.0
    xs = (x - mu) / sigma

    rng = np.random.default_rng(0)
    fit_idx = (rng.choice(len(xs), MAX_FIT_SAMPLES, replace=False)
               if len(xs) > MAX_FIT_SAMPLES else slice(None))
    km = KMeans(n_clusters=K, n_init=10, random_state=0)
    km.fit(xs[fit_idx])
    assignments = km.predict(xs)

    labels = np.full(mask.shape, np.nan, dtype=np.float32)
    labels[mask] = assignments.astype(np.float32)

    # auto labelling from cluster means in ORIGINAL band units
    n_valid = len(assignments)
    class_names: list[str] = []
    class_pcts: list[float] = []
    for cls in range(K):
        sel = assignments == cls
        pct = round(float(sel.sum()) / n_valid * 100, 1)
        if sel.any():
            mean = {f: float(x[sel, i].mean()) for i, f in enumerate(features)}
            name = _label(mean) or f"class {cls + 1}"
        else:  # empty cluster: no evidence, no semantic label
            name = f"class {cls + 1}"
        class_pcts.append(pct)
        class_names.append(name)
    # deduplicate labels ("water", "water (2)", ...)
    seen: dict[str, int] = {}
    for i, name in enumerate(class_names):
        seen[name] = seen.get(name, 0) + 1
        if seen[name] > 1:
            class_names[i] = f"{name} ({seen[name]})"

    png = out_dir / "landcover.png"
    tif = out_dir / "landcover.tif"
    categorical_png(labels, png, PALETTE[:K])
    save_geotiff(labels, profile, tif)

    dominant = int(np.argmax(class_pcts))
    total = labels.size
    stats = {
        "valid_pixel_pct": round(float(mask.sum()) / total * 100, 2),
        "classes": {class_names[i]: class_pcts[i] for i in range(K)},
    }
    findings_input = {
        "dominant_class": class_names[dominant],
        "dominant_pct": class_pcts[dominant],
        "n_classes": K,
    }
    return {
        "layers": [{
            "name": "Land cover (k-means)",
            "png_path": png.name,
            "geotiff_path": tif.name,
            "legend": classes_legend("Land cover (k-means)", [
                (PALETTE[i], f"{class_names[i]} — {class_pcts[i]}%")
                for i in range(K)]),
            "stats": stats,
        }],
        "stats": stats,
        "findings_input": findings_input,
    }
