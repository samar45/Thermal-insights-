"""Two-date change detection: NDVI differencing, CVA, class transitions.

Upload order is [before, after]; image B (after) is reprojected/resampled onto
image A's grid (bilinear). Three products:
- ΔNDVI map + connected change clusters (vegetation change, where and how big)
- Change Vector Analysis (CVA) magnitude: sqrt of the summed squared deltas of
  every computable index (NDVI, MNDWI, NDBI) — catches change that any single
  index would miss
- Coarse from→to class transitions (water / vegetation / other) yielding
  flooding, water-loss, clearing, and greening percentages

Requires overlapping footprints; overlap < 90% is reported as a warning.
"""
from __future__ import annotations

import numpy as np
from rasterio.warp import transform_bounds
from scipy import ndimage

from app.common import band, reproject_to_grid, safe_ratio, valid_mask
from app.render import categorical_png, classes_legend, colormap_png, gradient_legend, save_geotiff

REQUIRES = {"bands": ["red", "nir"], "pair": True, "max_resolution_m": None}

CHANGE_THRESHOLD = 0.2   # |ΔNDVI| beyond this counts as changed
TOP_CLUSTERS = 3
VEG_NDVI = 0.3           # coarse-class thresholds for transitions
WATER_MNDWI = 0.0


def _overlap_pct(profile: dict, profile_b: dict) -> float:
    """Footprint intersection as % of image A's footprint (in A's CRS)."""
    ax0, ay0, ax1, ay1 = profile["bounds"]
    bb = transform_bounds(profile_b["crs"], profile["crs"], *profile_b["bounds"])
    ix0, iy0 = max(ax0, bb[0]), max(ay0, bb[1])
    ix1, iy1 = min(ax1, bb[2]), min(ay1, bb[3])
    if ix0 >= ix1 or iy0 >= iy1:
        return 0.0
    a_area = (ax1 - ax0) * (ay1 - ay0)
    return round((ix1 - ix0) * (iy1 - iy0) / a_area * 100, 1)


INDEX_BANDS = {"NDVI": ("nir", "red"), "MNDWI": ("green", "swir16"),
               "NDBI": ("swir16", "nir")}


def _index(stack: np.ndarray, prof: dict, name: str) -> np.ndarray:
    a, b = INDEX_BANDS[name]
    return safe_ratio(band(stack, prof, a) - band(stack, prof, b),
                      band(stack, prof, a) + band(stack, prof, b))


def _index_pair(name: str, stack: np.ndarray, profile: dict,
                stack_b: np.ndarray, profile_b: dict
                ) -> tuple[np.ndarray, np.ndarray]:
    """Index for A (cloud/nodata-masked) and for B warped onto A's grid."""
    ia = _index(stack, profile, name)
    ia[~valid_mask(stack, profile)] = np.nan
    ib = _index(stack_b, profile_b, name)
    cloud_b = profile_b.get("cloud_mask")
    if cloud_b is not None:
        ib[cloud_b] = np.nan
    return ia, reproject_to_grid(ib, profile_b, profile)


def _has_bands(prof: dict, name: str) -> bool:
    return set(INDEX_BANDS[name]) <= prof["bands"].keys()


def _coarse_class(ndvi: np.ndarray, mndwi: np.ndarray) -> np.ndarray:
    """0 = other, 1 = vegetation, 2 = water; NaN where either index is NaN."""
    cls = np.zeros(ndvi.shape, dtype=np.float32)
    cls[ndvi > VEG_NDVI] = 1.0
    cls[mndwi > WATER_MNDWI] = 2.0  # water wins over vegetation
    cls[~(np.isfinite(ndvi) & np.isfinite(mndwi))] = np.nan
    return cls


def analyze(stack: np.ndarray, profile: dict) -> dict:
    out_dir = profile["out_dir"]
    stack_b = profile.get("stack_b")
    profile_b = profile.get("profile_b")
    if stack_b is None or profile_b is None:
        raise ValueError("second image missing from pair")
    if not {"red", "nir"} <= profile_b["bands"].keys():
        raise ValueError("second image lacks red/nir bands")

    overlap_pct: float | None = None
    alignment_assumed = True
    if profile["has_geo"] and profile_b["has_geo"]:
        alignment_assumed = False
        overlap_pct = _overlap_pct(profile, profile_b)
        if overlap_pct == 0.0:
            raise ValueError("image footprints do not overlap")

    nd_a, nd_b = _index_pair("NDVI", stack, profile, stack_b, profile_b)

    delta = (nd_b - nd_a).astype(np.float32)  # negative = vegetation loss
    valid = np.isfinite(delta)
    if not valid.any():
        raise ValueError("no jointly valid pixels between the two dates")

    changed = valid & (np.abs(delta) > CHANGE_THRESHOLD)
    n_valid = int(valid.sum())
    changed_pct = round(float(changed.sum()) / n_valid * 100, 1)
    loss_pct = round(float((changed & (delta < 0)).sum()) / n_valid * 100, 1)
    gain_pct = round(float((changed & (delta > 0)).sum()) / n_valid * 100, 1)

    clusters = _top_clusters(changed, delta, profile)

    # --- CVA magnitude over every computable index delta -------------------
    deltas: dict[str, np.ndarray] = {"NDVI": delta}
    for extra in ("MNDWI", "NDBI"):
        if _has_bands(profile, extra) and _has_bands(profile_b, extra):
            ea, eb = _index_pair(extra, stack, profile, stack_b, profile_b)
            deltas[extra] = (eb - ea).astype(np.float32)
    cva = np.sqrt(np.nansum([d ** 2 for d in deltas.values()], axis=0)
                  ).astype(np.float32)
    cva[~valid] = np.nan
    cva_mean = round(float(np.nanmean(cva)), 3)

    # --- coarse from→to class transitions (needs MNDWI for the water class)
    transitions: dict[str, float] = {}
    if "MNDWI" in deltas:
        ma, mb = _index_pair("MNDWI", stack, profile, stack_b, profile_b)
        cls_a = _coarse_class(nd_a, ma)
        cls_b = _coarse_class(nd_b, mb)
        both = valid & np.isfinite(cls_a) & np.isfinite(cls_b)
        n_both = max(int(both.sum()), 1)

        def pct(sel: np.ndarray) -> float:
            return round(float((sel & both).sum()) / n_both * 100, 2)

        transitions = {
            "new_water_pct": pct((cls_a != 2) & (cls_b == 2)),
            "lost_water_pct": pct((cls_a == 2) & (cls_b != 2)),
            "veg_loss_pct": pct((cls_a == 1) & (cls_b == 0)),
            "veg_gain_pct": pct((cls_a == 0) & (cls_b == 1)),
        }

    delta_png, delta_tif = out_dir / "ndvi_change.png", out_dir / "ndvi_change.tif"
    colormap_png(delta, delta_png, "RdBu", -1.0, 1.0)
    save_geotiff(delta, profile, delta_tif)

    classes = np.full(delta.shape, np.nan, dtype=np.float32)
    classes[valid] = 0.0
    classes[changed & (delta < 0)] = 1.0
    classes[changed & (delta > 0)] = 2.0
    mask_png = out_dir / "change_mask.png"
    categorical_png(classes, mask_png, ["#00000000", "#d32f2f", "#1976d2"])

    cva_png = out_dir / "change_magnitude.png"
    colormap_png(cva, cva_png, "viridis", 0.0, 1.0)

    stats = {
        "valid_pixel_pct": round(n_valid / delta.size * 100, 2),
        "changed_pct": changed_pct, "loss_pct": loss_pct, "gain_pct": gain_pct,
        "overlap_pct": overlap_pct,
        "alignment_assumed": alignment_assumed,
        "delta_ndvi_threshold": CHANGE_THRESHOLD,
        "cva_indices": sorted(deltas.keys()),
        "cva_mean": cva_mean,
        **transitions,
    }
    findings_input = {
        "changed_pct": changed_pct, "loss_pct": loss_pct, "gain_pct": gain_pct,
        "overlap_pct": overlap_pct, "alignment_assumed": alignment_assumed,
        "clusters": clusters,
        **transitions,
    }
    layers = [
        {"name": "NDVI change (after − before)", "png_path": delta_png.name,
         "geotiff_path": delta_tif.name,
         "legend": gradient_legend("ΔNDVI", "RdBu", -1.0, 1.0),
         "stats": stats},
        {"name": "Changed areas", "png_path": mask_png.name,
         "geotiff_path": None,
         "legend": classes_legend("Changed areas", [
             ("#d32f2f", f"loss (ΔNDVI < −{CHANGE_THRESHOLD})"),
             ("#1976d2", f"gain (ΔNDVI > {CHANGE_THRESHOLD})")]),
         "stats": stats},
        {"name": "Change magnitude (CVA)", "png_path": cva_png.name,
         "geotiff_path": None,
         "legend": gradient_legend(
             f"CVA over {'+'.join(sorted(deltas.keys()))}", "viridis", 0.0, 1.0),
         "stats": stats},
    ]
    return {"layers": layers, "stats": stats, "findings_input": findings_input}


def _top_clusters(changed: np.ndarray, delta: np.ndarray, profile: dict
                  ) -> list[dict]:
    """Largest connected changed regions with centroid pixel coordinates."""
    labelled, n = ndimage.label(changed)
    if n == 0:
        return []
    sizes = ndimage.sum_labels(changed, labelled, index=range(1, n + 1))
    order = np.argsort(sizes)[::-1][:TOP_CLUSTERS]
    res = profile.get("resolution_m")
    out: list[dict] = []
    for rank, i in enumerate(order, start=1):
        lab = int(i) + 1
        rows, cols = np.nonzero(labelled == lab)
        mean_delta = float(delta[rows, cols].mean())
        cluster = {
            "rank": rank,
            "size_px": int(sizes[i]),
            "centroid_rowcol": [round(float(rows.mean())), round(float(cols.mean()))],
            "direction": "loss" if mean_delta < 0 else "gain",
            "mean_delta_ndvi": round(mean_delta, 3),
        }
        if res:
            cluster["area_ha"] = round(int(sizes[i]) * res * res / 10_000, 2)
        out.append(cluster)
    return out
