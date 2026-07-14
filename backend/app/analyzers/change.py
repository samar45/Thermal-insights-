"""Two-date change detection: NDVI differencing + connected change clusters.

Upload order is [before, after]; image B (after) is reprojected/resampled onto
image A's grid (bilinear; nearest never needed here since only reflectance
bands are differenced). Requires overlapping footprints; overlap < 90% is
reported to the rules engine as a warning finding.
"""
from __future__ import annotations

import numpy as np
from rasterio.warp import Resampling, reproject, transform_bounds
from scipy import ndimage

from app.common import band, safe_ratio, valid_mask
from app.render import categorical_png, classes_legend, colormap_png, gradient_legend, save_geotiff

REQUIRES = {"bands": ["red", "nir"], "pair": True, "max_resolution_m": None}

CHANGE_THRESHOLD = 0.2  # |ΔNDVI| beyond this counts as changed
TOP_CLUSTERS = 3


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


def _ndvi_on_a_grid(stack_b: np.ndarray, profile_b: dict, profile: dict
                    ) -> np.ndarray:
    """NDVI of image B, cloud-masked, reprojected onto image A's grid."""
    nd_b = safe_ratio(band(stack_b, profile_b, "nir") - band(stack_b, profile_b, "red"),
                      band(stack_b, profile_b, "nir") + band(stack_b, profile_b, "red"))
    cloud_b = profile_b.get("cloud_mask")
    if cloud_b is not None:
        nd_b[cloud_b] = np.nan

    if not (profile["has_geo"] and profile_b["has_geo"]):
        if nd_b.shape != (profile["height"], profile["width"]):
            raise ValueError("pair without georeference must have identical size")
        return nd_b  # assume pixel-aligned

    dst = np.full((profile["height"], profile["width"]), np.nan, dtype=np.float32)
    reproject(
        source=nd_b, destination=dst,
        src_transform=profile_b["transform"], src_crs=profile_b["crs"],
        dst_transform=profile["transform"], dst_crs=profile["crs"],
        src_nodata=np.nan, dst_nodata=np.nan,
        resampling=Resampling.bilinear,
    )
    return dst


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

    nd_a = safe_ratio(band(stack, profile, "nir") - band(stack, profile, "red"),
                      band(stack, profile, "nir") + band(stack, profile, "red"))
    nd_a[~valid_mask(stack, profile)] = np.nan
    nd_b = _ndvi_on_a_grid(stack_b, profile_b, profile)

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

    delta_png, delta_tif = out_dir / "ndvi_change.png", out_dir / "ndvi_change.tif"
    colormap_png(delta, delta_png, "RdBu", -1.0, 1.0)
    save_geotiff(delta, profile, delta_tif)

    classes = np.full(delta.shape, np.nan, dtype=np.float32)
    classes[valid] = 0.0
    classes[changed & (delta < 0)] = 1.0
    classes[changed & (delta > 0)] = 2.0
    mask_png = out_dir / "change_mask.png"
    categorical_png(classes, mask_png, ["#00000000", "#d32f2f", "#1976d2"])

    stats = {
        "valid_pixel_pct": round(n_valid / delta.size * 100, 2),
        "changed_pct": changed_pct, "loss_pct": loss_pct, "gain_pct": gain_pct,
        "overlap_pct": overlap_pct,
        "alignment_assumed": alignment_assumed,
        "delta_ndvi_threshold": CHANGE_THRESHOLD,
    }
    findings_input = {
        "changed_pct": changed_pct, "loss_pct": loss_pct, "gain_pct": gain_pct,
        "overlap_pct": overlap_pct, "alignment_assumed": alignment_assumed,
        "clusters": clusters,
    }
    return {
        "layers": [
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
        ],
        "stats": stats,
        "findings_input": findings_input,
    }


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
