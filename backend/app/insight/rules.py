"""Thresholds + templates -> structured findings.

Finding: {"severity": "info|notable|alert", "domain_tags": [...], "text": str,
          "numbers": {...}}. Every number in `text` exists in `numbers` — the
narrator may rephrase text but never invent values.
"""
from __future__ import annotations

from typing import Any

SEVERITY_RANK = {"alert": 0, "notable": 1, "info": 2}
LENSES = ("agriculture", "environment", "security")


def _f(severity: str, tags: list[str], text: str, numbers: dict[str, Any]) -> dict:
    return {"severity": severity, "domain_tags": tags, "text": text,
            "numbers": numbers}


def generate(findings_inputs: dict[str, dict], profile: dict[str, Any],
             lens: str | None = None) -> list[dict]:
    findings: list[dict] = []

    cloud_pct = profile.get("cloud_pct")
    if cloud_pct is not None and cloud_pct >= 30:
        findings.append(_f(
            "notable", ["environment"],
            f"Cloud and shadow cover masks {cloud_pct}% of the scene; "
            "statistics describe the remaining clear area only.",
            {"cloud_pct": cloud_pct}))

    idx = findings_inputs.get("indices", {})
    if "dense_veg_pct" in idx:
        n = {"dense_veg_pct": idx["dense_veg_pct"], "ndvi_mean": idx["ndvi_mean"],
             "dense_ndvi_threshold": 0.6}
        if idx["dense_veg_pct"] >= 25:
            findings.append(_f(
                "info", ["agriculture"],
                f"Dense, healthy vegetation covers {n['dense_veg_pct']}% of the "
                f"valid area (mean NDVI {n['ndvi_mean']}).", n))
        elif idx["dense_veg_pct"] < 5:
            findings.append(_f(
                "info", ["agriculture", "environment"],
                f"Very little dense vegetation is present "
                f"({n['dense_veg_pct']}% above NDVI 0.6; mean NDVI "
                f"{n['ndvi_mean']}).", n))
    if "visible_green_pct" in idx:  # RGB-only image (no infrared)
        n = {"visible_green_pct": idx["visible_green_pct"],
             "vari_mean": idx["vari_mean"]}
        findings.append(_f(
            "info", ["agriculture", "environment"],
            f"Estimated green vegetation cover is {n['visible_green_pct']}% "
            "(from visible colours only — this image has no infrared band, so "
            "this is an approximation, not a true NDVI measurement).", n))
    if idx.get("sparse_veg_pct", 0) >= 60 and idx.get("dense_veg_pct", 0) >= 5:
        findings.append(_f(
            "notable", ["agriculture"],
            f"Most of the scene ({idx['sparse_veg_pct']}%) is bare or sparsely "
            "vegetated while dense crops remain elsewhere — consistent with "
            "partial harvest, fallow rotation, or crop stress.",
            {"sparse_veg_pct": idx["sparse_veg_pct"],
             "dense_veg_pct": idx["dense_veg_pct"]}))
    # dedicated water analyzer (Otsu) supersedes the fixed-threshold estimate
    wa = findings_inputs.get("water", {})
    if "water_pct" in wa:
        if wa["water_pct"] >= 1:
            n = {k: v for k, v in wa.items() if k != "stats"}
            body = (f" across {wa['n_water_bodies']} distinct bodies"
                    if wa.get("n_water_bodies", 0) > 1 else "")
            largest = (f"; the largest spans {wa['largest_body_ha']} ha"
                       if wa.get("largest_body_ha") else "")
            findings.append(_f(
                "info", ["environment"],
                f"Surface water covers {wa['water_pct']}% of the valid area"
                f"{body}{largest} ({wa['index_used']}, auto threshold).", n))
    elif idx.get("water_pct", 0) >= 2:
        findings.append(_f(
            "info", ["environment"],
            f"Open water covers about {idx['water_pct']}% of the valid area.",
            {"water_pct": idx["water_pct"]}))
    if idx.get("built_pct", 0) >= 15:
        findings.append(_f(
            "info", ["security"],
            f"Built-up or impervious surfaces cover roughly "
            f"{idx['built_pct']}% of the valid area.",
            {"built_pct": idx["built_pct"]}))

    th = findings_inputs.get("thermal", {})
    if "max_temp_c" in th:
        n = dict(th)
        if th["max_temp_c"] >= 45:
            findings.append(_f(
                "alert", ["environment", "security"],
                f"Peak land-surface temperature reaches {n['max_temp_c']} °C "
                f"(scene mean {n['mean_temp_c']} °C, 95th-percentile "
                f"{n['p95_temp_c']} °C). The hottest {n['hotspot_pct']}% of "
                f"pixels exceed {n['hotspot_threshold_c']} °C.", n))
        elif th["max_temp_c"] - th["mean_temp_c"] >= 10:
            findings.append(_f(
                "notable", ["security", "environment"],
                f"Localised thermal hotspots: hottest pixels reach "
                f"{n['max_temp_c']} °C against a scene mean of "
                f"{n['mean_temp_c']} °C.", n))
        if "uhi_signal_c" in th and th["uhi_signal_c"] >= 2:
            findings.append(_f(
                "notable", ["environment"],
                f"Urban heat island: built-up and bare ground averages "
                f"{th['uhi_signal_c']} °C hotter than vegetated ground "
                f"({th['urban_mean_c']} °C vs {th['vegetation_mean_c']} °C).",
                {k: th[k] for k in ("uhi_signal_c", "urban_mean_c",
                                    "vegetation_mean_c")}))

    bu = findings_inputs.get("burn", {})
    if bu.get("burned_pct", 0) >= 0.5:
        n = {k: v for k, v in bu.items() if k != "stats"}
        where = ""
        if bu.get("largest_burn_rowcol"):
            r, c = bu["largest_burn_rowcol"]
            where = f", largest scar centred near row {r}, col {c}"
        if bu.get("largest_burn_ha"):
            where += f" (~{bu['largest_burn_ha']} ha)"
        sev = "alert" if bu.get("moderate_plus_pct", 0) >= 0.5 else "notable"
        findings.append(_f(
            sev, ["environment", "agriculture"],
            f"Burn-severity mapping (dNBR) classifies {bu['burned_pct']}% of "
            f"the overlapping area as burned"
            f" ({bu.get('moderate_plus_pct', 0)}% moderate-or-high severity)"
            f"{where}. Note: agricultural clearing can produce similar "
            "spectral signals.", n))

    an = findings_inputs.get("anomaly", {})
    if an.get("rx_anomaly_pct", 0) >= 0.2:
        numbers = {k: v for k, v in an.items() if k != "stats"}
        where = ""
        if an.get("top_rx_rowcol"):
            r, c = an["top_rx_rowcol"]
            where = f", strongest at row {r}, col {c}"
        findings.append(_f(
            "notable", ["security"],
            f"Pixel-level RX detection flags {an['rx_anomaly_pct']}% of pixels "
            f"as spectrally anomalous{where}.", numbers))
    if an.get("anomaly_pct", 0) >= 0.5:
        numbers = {k: v for k, v in an.items() if k != "stats"}
        where = (f" (strongest at pixel {an['top_anomaly_rowcol']})"
                 if an.get("top_anomaly_rowcol") else "")
        findings.append(_f(
            "notable", ["security"],
            f"Statistical anomalies cover {an['anomaly_pct']}% of the "
            f"scene{where}.", numbers))

    cl = findings_inputs.get("cluster", {})
    if "dominant_class" in cl:
        findings.append(_f(
            "info", ["agriculture", "environment"],
            f"Land cover is dominated by {cl['dominant_class']} "
            f"({cl['dominant_pct']}% of valid pixels).",
            {k: v for k, v in cl.items() if k not in ("classes", "stats")}))

    ch = findings_inputs.get("change", {})
    if "changed_pct" in ch:
        n = {k: v for k, v in ch.items() if k not in ("clusters", "stats")}
        sev = "alert" if ch["changed_pct"] >= 15 else (
            "notable" if ch["changed_pct"] >= 3 else "info")
        findings.append(_f(
            sev, ["agriculture", "environment", "security"],
            f"Between the two dates, {n['changed_pct']}% of the overlapping "
            "area changed significantly.", n))
        # only report a cluster when the change is more than pixel noise
        if (ch.get("clusters") and ch["changed_pct"] >= 1
                and ch["clusters"][0]["size_px"] >= 25):
            top = ch["clusters"][0]
            numbers = dict(top)
            if "area_ha" in top:
                extent = f"{top['area_ha']} ha"
            else:
                extent = f"{top['size_px']} px"
            row, col = top["centroid_rowcol"]
            findings.append(_f(
                "notable", ["agriculture", "environment"],
                f"The largest change cluster is a vegetation {top['direction']} "
                f"of {extent} centred near row {row}, col {col} "
                f"(mean ΔNDVI {top['mean_delta_ndvi']}).", numbers))
        if ch.get("overlap_pct") is not None and ch["overlap_pct"] < 90:
            findings.append(_f(
                "notable", ["environment"],
                f"The two images overlap on only {ch['overlap_pct']}% of their "
                "footprints; change statistics cover the overlap only.",
                {"overlap_pct": ch["overlap_pct"]}))
        if ch.get("new_water_pct", 0) >= 1:
            findings.append(_f(
                "alert", ["environment"],
                f"Newly flooded area: {ch['new_water_pct']}% of the "
                "overlapping area changed from land to water between the "
                "two dates.", {"new_water_pct": ch["new_water_pct"]}))
        if ch.get("lost_water_pct", 0) >= 1:
            findings.append(_f(
                "notable", ["environment"],
                f"Water loss: {ch['lost_water_pct']}% of the overlapping "
                "area changed from water to land (drawdown or drying).",
                {"lost_water_pct": ch["lost_water_pct"]}))
        if ch.get("veg_gain_pct", 0) >= 5:
            findings.append(_f(
                "info", ["agriculture", "environment"],
                f"Greening: {ch['veg_gain_pct']}% of the overlapping area "
                "gained vegetation cover.",
                {"veg_gain_pct": ch["veg_gain_pct"]}))
        if ch.get("alignment_assumed"):
            findings.append(_f(
                "notable", ["environment"],
                "The image pair carries no verifiable georeference; pixel "
                "alignment was assumed from matching dimensions and change "
                "statistics are unverified.", {"changed_pct": ch["changed_pct"]}))

    return sort_findings(findings, lens)


def sort_findings(findings: list[dict], lens: str | None) -> list[dict]:
    """Severity first; within severity, the chosen domain lens floats up."""
    def key(f: dict) -> tuple:
        lens_miss = 0 if (lens and lens in f["domain_tags"]) else 1
        return (SEVERITY_RANK[f["severity"]], lens_miss)
    return sorted(findings, key=key)
