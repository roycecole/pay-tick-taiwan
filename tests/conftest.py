"""pytest 共用 fixture：cfg（09:00–18:00、月薪 40000）、cal、cfg_started（11/16 到職）。"""

import pytest

from paytick import config as cfgmod
from paytick.workcal import WorkCalendar

from helpers import BASE


@pytest.fixture
def cfg(tmp_path):
    return cfgmod.from_dict(BASE, tmp_path / "config.toml")


@pytest.fixture
def cal():
    return WorkCalendar()


@pytest.fixture
def cfg_started(tmp_path):
    d = dict(BASE, employment={"start_date": "2026-11-16"})
    return cfgmod.from_dict(d, tmp_path / "config.toml")
