from __future__ import annotations

from datetime import timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services.body_service import body_mass_index, size_text
from taskfy.core.time_utils import local_today


@pytest.fixture
def body(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path)).body_service


def test_one_value_of_each_measure_a_day(body):
    before = local_today() - timedelta(days=30)
    body.save({"height": 180, "weight": 90}, before)
    body.save({"weight": 82})
    body.save({"weight": 81})
    history = body.history()
    assert history["weight"] == [(before, 90), (local_today(), 81)]
    assert body_mass_index(history) == 25
    body.remove("weight", local_today())
    assert body.history()["weight"] == [(before, 90)]
    assert body_mass_index({"weight": history["weight"]}) is None


def test_a_wrong_value_keeps_nothing(body):
    for values in ({}, {"weight": 80, "height": 1.8}, {"weight": float("nan")}):
        with pytest.raises(ValidationError):
            body.save(values)
    with pytest.raises(ValidationError):
        body.save({"weight": 80}, local_today() + timedelta(days=1))
    assert body.history() == {}


def test_texts():
    assert (size_text("weight", 80.5), size_text("fat", 18)) == ("80,5 kg", "18%")
