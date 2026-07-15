from __future__ import annotations

import pytest

from app.insight import narrator

PROFILE = {"width": 192, "height": 192, "resolution_m": 10.0,
           "crs": "EPSG:32643", "is_pair": False, "cloud_pct": 2.44,
           "bands": {"red": 2, "nir": 3}}
FINDINGS = [
    {"severity": "alert", "domain_tags": ["environment"],
     "text": "Peak surface temperature reaches 61.3 °C.",
     "numbers": {"max_temp_c": 61.3}},
    {"severity": "info", "domain_tags": ["agriculture"],
     "text": "Dense, healthy vegetation covers 41.2% of the valid area.",
     "numbers": {"dense_veg_pct": 41.2}},
]
LAYERS = [
    {"name": "NDVI", "stats": {"mean": 0.575, "valid_pixel_pct": 100.0}},
    {"name": "Land cover (k-means)",
     "stats": {"classes": {"water": 10.0, "dense vegetation": 60.0,
                           "bare soil": 30.0}}},
]
SKIPS = [{"analyzer": "thermal", "skipped_because": "missing bands: thermal"}]


def test_template_report_contains_everything() -> None:
    md = narrator.build_template_report(PROFILE, FINDINGS, LAYERS, SKIPS,
                                        lens="agriculture")
    assert "# Satellite image analysis report" in md
    assert "agriculture lens" in md
    assert "### Alerts" in md and "61.3" in md
    assert "### Context" in md and "41.2%" in md
    assert "**NDVI** — mean 0.575" in md
    assert "dominant class: dense vegetation (60.0%)" in md
    assert "**thermal** — missing bands: thermal" in md
    assert "EPSG:32643" in md


def test_no_findings_message() -> None:
    md = narrator.build_template_report(PROFILE, [], LAYERS, [], lens=None)
    assert "No rule thresholds were crossed" in md


def test_offline_uses_template(monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance: report generates with network disabled (no key set)."""
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    md, source = narrator.narrate(PROFILE, FINDINGS, LAYERS, SKIPS)
    assert source == "template"
    assert "61.3" in md


def test_llm_failure_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")

    def boom(*args: object, **kwargs: object) -> str:
        raise RuntimeError("network down")

    monkeypatch.setattr(narrator, "_narrate_llm", boom)
    md, source = narrator.narrate(PROFILE, FINDINGS, LAYERS, SKIPS)
    assert source == "template"
    assert "61.3" in md


def test_llm_path_used_when_available(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(narrator, "_narrate_llm",
                        lambda template, lens: "# Narrated\n61.3")
    md, source = narrator.narrate(PROFILE, FINDINGS, LAYERS, SKIPS)
    assert source == "claude"
    assert md.startswith("# Narrated")
