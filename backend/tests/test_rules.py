from __future__ import annotations

from app.insight import rules


def test_dense_vegetation_finding() -> None:
    out = rules.generate(
        {"indices": {"ndvi_mean": 0.55, "dense_veg_pct": 41.2,
                     "sparse_veg_pct": 10.0}},
        {"cloud_pct": 0.0})
    assert len(out) == 1
    f = out[0]
    assert f["severity"] == "info"
    assert "agriculture" in f["domain_tags"]
    assert "41.2" in f["text"]
    assert f["numbers"]["dense_veg_pct"] == 41.2


def test_thermal_alert_over_45c() -> None:
    out = rules.generate(
        {"thermal": {"max_temp_c": 61.3, "mean_temp_c": 24.0, "p95_temp_c": 55.0,
                     "hotspot_threshold_c": 30.1, "hotspot_pct": 5.0}},
        {"cloud_pct": 0.0})
    assert out[0]["severity"] == "alert"
    assert "61.3" in out[0]["text"]


def test_cloud_finding_and_severity_order() -> None:
    out = rules.generate(
        {"thermal": {"max_temp_c": 61.3, "mean_temp_c": 24.0, "p95_temp_c": 55.0,
                     "hotspot_threshold_c": 30.1, "hotspot_pct": 5.0},
         "indices": {"ndvi_mean": 0.5, "dense_veg_pct": 30.0,
                     "sparse_veg_pct": 5.0}},  # noqa
        {"cloud_pct": 45.0})
    severities = [f["severity"] for f in out]
    assert severities == sorted(severities, key=lambda s: rules.SEVERITY_RANK[s])
    assert severities[0] == "alert"


def test_lens_floats_matching_tags() -> None:
    findings = [
        {"severity": "info", "domain_tags": ["agriculture"], "text": "a", "numbers": {}},
        {"severity": "info", "domain_tags": ["security"], "text": "b", "numbers": {}},
    ]
    out = rules.sort_findings(findings, "security")
    assert out[0]["domain_tags"] == ["security"]


def test_no_numbers_invented() -> None:
    """Every numeric value quoted in text exists in the numbers dict."""
    import re
    out = rules.generate(
        {"indices": {"ndvi_mean": 0.512, "dense_veg_pct": 33.3,
                     "sparse_veg_pct": 61.0, "water_pct": 4.5,
                     "built_pct": 22.0}},
        {"cloud_pct": 31.0})
    for f in out:
        quoted = set(re.findall(r"\d+(?:\.\d+)?", f["text"]))
        allowed = {str(v) for v in f["numbers"].values()}
        assert quoted <= allowed, (f["text"], f["numbers"])
