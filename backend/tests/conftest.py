from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import make_fixtures  # noqa: E402

FIXTURES = make_fixtures.FIXTURES


@pytest.fixture(scope="session", autouse=True)
def ensure_fixtures() -> None:
    make_fixtures.FIXTURES.mkdir(exist_ok=True)
    wanted = ["s2_agri.tif", "s2_agri_later.tif", "synthetic_anomaly.tif",
              "landsat_thermal.tif"]
    if not all((FIXTURES / name).exists() for name in wanted):
        make_fixtures.main()


@pytest.fixture()
def s2_agri() -> Path:
    return FIXTURES / "s2_agri.tif"


@pytest.fixture()
def s2_agri_later() -> Path:
    return FIXTURES / "s2_agri_later.tif"


@pytest.fixture()
def synthetic_anomaly() -> Path:
    return FIXTURES / "synthetic_anomaly.tif"


@pytest.fixture()
def landsat_thermal() -> Path:
    return FIXTURES / "landsat_thermal.tif"
