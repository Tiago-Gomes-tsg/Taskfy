from __future__ import annotations

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services.achievement_service import Measure, number_text


@pytest.fixture
def world(tmp_path):
    """The service and a dict of what was studied, by notebook. The empty name is the total."""
    done = {"": 0, "Chinês": 0}
    service = build_services(AppConfig.for_testing(tmp_path)).achievement_service
    service.add_measure(Measure("study.test", "study", "Cartões revisados", "cartões", lambda subject: done[subject]))
    service.add_measure(
        Measure("study.of", "study", "Cartões do caderno", "cartões", lambda subject: done.get(subject, 0), lambda: ["Chinês"])
    )
    return service, done


def test_a_goal_is_won_by_itself_and_only_once(world):
    service, done = world
    service.create("study", "Cem cartões", measure="study.test", target=100)
    assert service.fresh("study") == []
    done[""] = 40
    [waiting] = service.waiting("study")
    assert (waiting.progress, waiting.progress_text) == (0.4, "40 de 100 cartões")
    done[""] = 100
    assert [item.title for item in service.fresh("study")] == ["Cem cartões"]
    assert service.fresh("study") == [] and service.waiting() == []
    done[""] = 0  # What was won stays won.
    assert len(service.earned("study")) == 1


def test_an_undone_goal_comes_back_only_with_more_done(world):
    service, done = world
    service.create("study", "Dez", measure="study.test", target=10)
    done[""] = 12
    assert len(service.fresh("study")) == 1
    service.undo(service.earned()[0])
    assert service.earned() == [] and len(service.waiting()) == 1
    done[""] = 13
    assert len(service.fresh("study")) == 1

    service.undo(service.earned()[0])
    done[""] = 2  # It had been a mistake, now corrected.
    assert service.earned() == []
    done[""] = 10
    assert len(service.earned()) == 1


def test_goals_of_a_subject_and_from_now(world):
    service, done = world
    done["Chinês"] = 50
    with pytest.raises(ValidationError):
        service.create("study", "Já feita", measure="study.of", target=20, subject="chines")
    service.create("study", "Mais vinte", measure="study.of", target=20, subject="chines", from_now=True)
    assert service.waiting()[0].progress == 0
    done["Chinês"] = 70
    assert [item.title for item in service.earned()] == ["Mais vinte"]


def test_given_by_hand(world):
    service, _done = world
    made = service.create("life", "Li um livro")
    assert service.waiting()[0].by_hand
    service.give(made)
    service.undo(service.earned()[0])
    assert len(service.waiting()) == 1
    service.create("study", "Primeira prova", earned=True)
    assert [item.title for item in service.earned()] == ["Primeira prova"]


@pytest.mark.parametrize(
    "values",
    [
        {"area": "outra", "title": "A"},
        {"area": "study", "title": " "},
        {"area": "study", "title": "A", "measure": "gym.days"},
        {"area": "study", "title": "A", "measure": "study.of", "subject": "Nada"},
        {"area": "study", "title": "A", "measure": "study.test", "target": 0},
        {"area": "study", "title": "A", "measure": "study.test", "target": float("nan")},
        {"area": "study", "title": "repetida"},
    ],
)
def test_wrong_goals_are_refused(world, values):
    service, _done = world
    service.create("study", "Repetida")
    with pytest.raises(ValidationError):
        service.create(**values)


def test_a_measure_of_a_newer_version_waits(world):
    service, _done = world
    service.repository.add(area="study", title="Do futuro", measure="study.unknown", target=5)
    assert service.earned() == [] and service.waiting()[0].progress == 0


def test_numbers():
    assert [number_text(value) for value in (0, 42.5, 1234, 1000000)] == ["0", "42,5", "1.234", "1.000.000"]
