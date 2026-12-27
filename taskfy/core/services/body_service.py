"""Height, weight and sizes of the body over time.

They are personal: they stay on the devices of the person, and no agent has a tool to read them.
The rules here are repeated in celular/src/corpo.js, for the phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from taskfy.core.errors import ValidationError
from taskfy.core.repositories.body_repository import BodyRepository
from taskfy.core.services.achievement_service import number_text
from taskfy.core.time_utils import local_today


@dataclass(frozen=True, slots=True)
class Size:
    key: str
    title: str
    unit: str
    least: float
    most: float


SIZES = (
    Size("height", "Altura", "cm", 50, 260),
    Size("weight", "Peso", "kg", 20, 400),
    Size("fat", "Gordura corporal", "%", 1, 75),
    Size("neck", "Pescoço", "cm", 15, 100),
    Size("shoulders", "Ombros", "cm", 40, 250),
    Size("chest", "Peito", "cm", 40, 250),
    Size("waist", "Cintura", "cm", 30, 250),
    Size("belly", "Abdômen", "cm", 30, 250),
    Size("hips", "Quadril", "cm", 30, 250),
    Size("right_arm", "Braço direito", "cm", 10, 100),
    Size("left_arm", "Braço esquerdo", "cm", 10, 100),
    Size("right_thigh", "Coxa direita", "cm", 20, 150),
    Size("left_thigh", "Coxa esquerda", "cm", 20, 150),
    Size("right_calf", "Panturrilha direita", "cm", 10, 100),
    Size("left_calf", "Panturrilha esquerda", "cm", 10, 100),
)
BY_KEY = {item.key: item for item in SIZES}


class BodyService:
    def __init__(self, repository: BodyRepository):
        self.repository = repository

    def history(self) -> dict[str, list[tuple[date, float]]]:
        """The values of each measure that has any, from the oldest to the newest."""
        found: dict[str, list[tuple[date, float]]] = {}
        for item in self.repository.measures():
            if item.measure in BY_KEY:
                found.setdefault(item.measure, []).append((date.fromisoformat(item.day), item.value))
        return found

    def save(self, values: dict[str, float], day: date | None = None) -> None:
        """All or none. A second value on the same day replaces the first."""
        day = day or local_today()
        if day > local_today():
            raise ValidationError("Escolha hoje ou um dia que já passou.")
        if not values:
            raise ValidationError("Preencha pelo menos uma medida.")
        for key, value in values.items():
            size = BY_KEY[key]
            if not size.least <= value <= size.most:
                raise ValidationError(
                    f"{size.title}: use um valor de {number_text(size.least)} a {number_text(size.most)} {size.unit}."
                )
        for key, value in values.items():
            self.repository.save(key, day.isoformat(), round(value, 2))

    def remove(self, key: str, day: date) -> None:
        self.repository.remove(key, day.isoformat())


def body_mass_index(history: dict[str, list[tuple[date, float]]]) -> float | None:
    """The BMI, from the newest height and weight."""
    if not history.get("height") or not history.get("weight"):
        return None
    return round(history["weight"][-1][1] / (history["height"][-1][1] / 100) ** 2, 1)


def size_text(key: str, value: float) -> str:
    unit = BY_KEY[key].unit
    return number_text(value) + ("%" if unit == "%" else f" {unit}")
