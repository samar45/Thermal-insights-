"""Tests for the dNBR burn-severity analyzer."""
from __future__ import annotations

from pathlib import Path

import pytest

from app import ingest
from app.analyzers import burn
from tests.make_fixtures import BURN_BLOCK


def _load_pair(s2_agri: Path, s2_agri_later: Path, out_dir: Path) -> tuple:
    stack, profile = ingest.load(s2_agri)
    stack_b, profile_b = ingest.load(s2_agri_later)
    profile["is_pair"] = True
    profile["stack_b"] = stack_b
    profile["profile_b"] = profile_b
    profile["out_dir"] = out_dir
    return stack, profile


def test_burn_scar_detected(s2_agri: Path, s2_agri_later: Path, tmp_path: Path) -> None:
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    result = burn.analyze(stack, profile)
    stats = result["stats"]

    # true scar is ~2304 px out of ~35700 valid -> ~6.5%
    assert 4 <= stats["high_pct"] <= 9
    # burn must be dominated by the real scar, not the harvest block
    assert stats["burned_pct"] < 12
    assert stats["burned_pct"] <= stats["high_pct"] + 3


def test_largest_burn_centroid_inside_scar(
    s2_agri: Path, s2_agri_later: Path, tmp_path: Path
) -> None:
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    result = burn.analyze(stack, profile)
    row, col = result["findings_input"]["largest_burn_rowcol"]
    rows, cols = BURN_BLOCK
    assert rows.start <= row < rows.stop
    assert cols.start <= col < cols.stop


def test_harvest_block_not_burned(
    s2_agri: Path, s2_agri_later: Path, tmp_path: Path
) -> None:
    # NBR_after gate must exclude the harvested block; the scar dominates burn area
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    result = burn.analyze(stack, profile)
    stats = result["stats"]
    assert stats["burned_pct"] <= stats["high_pct"] + 3


def test_findings_and_stats_shape(
    s2_agri: Path, s2_agri_later: Path, tmp_path: Path
) -> None:
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    result = burn.analyze(stack, profile)
    for key in ("valid_pixel_pct", "burned_pct", "low_pct", "moderate_pct",
                "high_pct", "dnbr_p98"):
        assert key in result["stats"]
    fi = result["findings_input"]
    assert "moderate_plus_pct" in fi
    assert "largest_burn_ha" in fi  # resolution_m is set for this fixture


def test_missing_second_image_raises(s2_agri: Path, tmp_path: Path) -> None:
    stack, profile = ingest.load(s2_agri)
    profile["out_dir"] = tmp_path
    with pytest.raises(ValueError):
        burn.analyze(stack, profile)


def test_second_image_lacks_bands_raises(
    s2_agri: Path, s2_agri_later: Path, tmp_path: Path
) -> None:
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    profile["profile_b"]["bands"] = {"red": 2}
    with pytest.raises(ValueError):
        burn.analyze(stack, profile)


def test_output_files_written(
    s2_agri: Path, s2_agri_later: Path, tmp_path: Path
) -> None:
    stack, profile = _load_pair(s2_agri, s2_agri_later, tmp_path)
    burn.analyze(stack, profile)
    assert (tmp_path / "dnbr.png").exists()
    assert (tmp_path / "burn_severity.png").exists()
    assert (tmp_path / "dnbr.tif").exists()
