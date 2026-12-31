"""The physical assessment: measures of the body on each day, and how they change.

They are personal: they stay on the devices of the person. The agent reads and writes them because the person asked for it.
The rules here are repeated in celular/src/corpo.js, for the phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from math import floor

from taskfy.core.errors import ValidationError
from taskfy.core.repositories.body_repository import BodyRepository
from taskfy.core.services.achievement_service import number_text
from taskfy.core.text import fold
from taskfy.core.time_utils import local_today

MAX_NOTE = 2000


@dataclass(frozen=True, slots=True)
class Size:
    key: str
    title: str
    unit: str
    least: float
    most: float


# Every one is optional. The kind of a value is its key, so a key never changes.
PARTS = (
    (
        "Geral",
        (
            Size("height", "Altura", "cm", 50, 260),
            Size("weight", "Peso", "kg", 20, 400),
        ),
    ),
    (
        "Composição e bioimpedância",
        (
            Size("fat", "Gordura corporal", "%", 1, 75),
            Size("fat_mass", "Massa de gordura", "kg", 1, 300),
            Size("lean_mass", "Massa magra", "kg", 10, 250),
            Size("muscle_mass", "Massa muscular", "kg", 5, 200),
            Size("muscle", "Músculo esquelético", "%", 5, 80),
            Size("water", "Água corporal", "%", 10, 90),
            Size("water_mass", "Água total", "L", 5, 150),
            Size("bone_mass", "Massa óssea", "kg", 1, 20),
            Size("protein", "Proteína", "%", 1, 50),
            Size("visceral", "Gordura visceral", "nível", 1, 60),
            Size("basal", "Metabolismo basal", "kcal", 500, 6000),
            Size("body_age", "Idade metabólica", "anos", 5, 120),
            Size("phase", "Ângulo de fase", "°", 1, 20),
        ),
    ),
    (
        "Bioimpedância por segmento",
        (
            Size("lean_right_arm", "Massa magra no braço direito", "kg", 0, 100),
            Size("lean_left_arm", "Massa magra no braço esquerdo", "kg", 0, 100),
            Size("lean_trunk", "Massa magra no tronco", "kg", 0, 100),
            Size("lean_right_leg", "Massa magra na perna direita", "kg", 0, 100),
            Size("lean_left_leg", "Massa magra na perna esquerda", "kg", 0, 100),
            Size("fat_right_arm", "Gordura no braço direito", "kg", 0, 100),
            Size("fat_left_arm", "Gordura no braço esquerdo", "kg", 0, 100),
            Size("fat_trunk", "Gordura no tronco", "kg", 0, 100),
            Size("fat_right_leg", "Gordura na perna direita", "kg", 0, 100),
            Size("fat_left_leg", "Gordura na perna esquerda", "kg", 0, 100),
        ),
    ),
    (
        "Medidas",
        (
            Size("neck", "Pescoço", "cm", 15, 100),
            Size("shoulders", "Ombros", "cm", 40, 250),
            Size("chest", "Peito", "cm", 40, 250),
            Size("waist", "Cintura", "cm", 30, 250),
            Size("belly", "Abdômen", "cm", 30, 250),
            Size("hips", "Quadril", "cm", 30, 250),
            Size("right_arm", "Braço direito", "cm", 10, 100),
            Size("left_arm", "Braço esquerdo", "cm", 10, 100),
            Size("right_flexed", "Braço direito contraído", "cm", 10, 100),
            Size("left_flexed", "Braço esquerdo contraído", "cm", 10, 100),
            Size("right_forearm", "Antebraço direito", "cm", 10, 80),
            Size("left_forearm", "Antebraço esquerdo", "cm", 10, 80),
            Size("wrist", "Punho", "cm", 8, 40),
            Size("right_thigh", "Coxa direita", "cm", 20, 150),
            Size("left_thigh", "Coxa esquerda", "cm", 20, 150),
            Size("right_calf", "Panturrilha direita", "cm", 10, 100),
            Size("left_calf", "Panturrilha esquerda", "cm", 10, 100),
            Size("ankle", "Tornozelo", "cm", 10, 60),
        ),
    ),
    (
        "Dobras cutâneas",
        (
            Size("fold_triceps", "Dobra do tríceps", "mm", 1, 120),
            Size("fold_biceps", "Dobra do bíceps", "mm", 1, 120),
            Size("fold_subscapular", "Dobra subescapular", "mm", 1, 120),
            Size("fold_chest", "Dobra peitoral", "mm", 1, 120),
            Size("fold_axilla", "Dobra axilar média", "mm", 1, 120),
            Size("fold_iliac", "Dobra suprailíaca", "mm", 1, 120),
            Size("fold_belly", "Dobra abdominal", "mm", 1, 120),
            Size("fold_thigh", "Dobra da coxa", "mm", 1, 120),
            Size("fold_calf", "Dobra da panturrilha", "mm", 1, 120),
        ),
    ),
    (
        "Saúde",
        (
            Size("pulse", "Frequência cardíaca em repouso", "bpm", 20, 250),
            Size("systolic", "Pressão máxima", "mmHg", 50, 300),
            Size("diastolic", "Pressão mínima", "mmHg", 20, 200),
            Size("oxygen", "Saturação de oxigênio", "%", 50, 100),
        ),
    ),
    (
        "Testes físicos",
        (
            Size("vo2", "VO₂ máximo", "ml/kg/min", 5, 100),
            Size("pushups", "Flexões sem parar", "rep.", 1, 1000),
            Size("situps", "Abdominais em 1 minuto", "rep.", 1, 300),
            Size("plank", "Prancha", "s", 1, 36000),
            Size("reach", "Sentar e alcançar", "cm", 0, 100),
            Size("right_grip", "Força da mão direita", "kg", 1, 150),
            Size("left_grip", "Força da mão esquerda", "kg", 1, 150),
        ),
    ),
)
SIZES = tuple(size for _title, sizes in PARTS for size in sizes)
BY_KEY = {item.key: item for item in SIZES}
History = dict[str, list[tuple[date, float]]]


class BodyService:
    def __init__(self, repository: BodyRepository):
        self.repository = repository

    def history(self) -> History:
        """The values of each measure that has any, from the oldest to the newest."""
        found: History = {}
        for item in self.repository.measures():
            if item.measure in BY_KEY:
                found.setdefault(item.measure, []).append((date.fromisoformat(item.day), item.value))
        return found

    def notes(self) -> dict[date, str]:
        return {date.fromisoformat(item.day): item.note for item in self.repository.notes() if item.note}

    def days(self) -> list[date]:
        """The days with an assessment, even of one measure, from the newest to the oldest."""
        measured = {day for values in self.history().values() for day, _value in values}
        return sorted(measured | set(self.notes()), reverse=True)

    def sheet(self, day: date) -> dict[str, float]:
        """What was measured on a day, in the order of the screen."""
        found = {key: value for key, values in self.history().items() for when, value in values if when == day}
        return {size.key: found[size.key] for size in SIZES if size.key in found}

    def before(self, day: date) -> dict[str, tuple[date, float]]:
        """The last value of each measure before a day."""
        found = {}
        for key, values in self.history().items():
            if earlier := [item for item in values if item[0] < day]:
                found[key] = earlier[-1]
        return found

    def save(self, values: dict[str, float | None], day: date | None = None, note: str | None = None) -> None:
        """All or none. A second value on the same day replaces the first, and an empty one takes it away."""
        day = day or local_today()
        if day > local_today():
            raise ValidationError("Escolha hoje ou um dia que já passou.")
        if not values and note is None:
            raise ValidationError("Preencha pelo menos um campo.")
        for key, value in values.items():
            size = BY_KEY[key]
            if value is not None and not size.least <= value <= size.most:
                unit = f" {size.unit}" if size.unit else ""
                raise ValidationError(f"{size.title}: use um valor de {number_text(size.least)} a {number_text(size.most)}{unit}.")
        if note is not None and len(note.strip()) > MAX_NOTE:
            raise ValidationError(f"As observações vão até {number_text(MAX_NOTE)} letras.")
        for key, value in values.items():
            if value is None:
                self.repository.remove(key, day.isoformat())
            else:
                self.repository.save(key, day.isoformat(), round(value, 2))
        if note is not None:
            self.repository.save_note(day.isoformat(), note.strip())

    def remove(self, key: str, day: date) -> None:
        self.repository.remove(key, day.isoformat())

    def remove_day(self, day: date) -> None:
        for key in self.sheet(day):
            self.repository.remove(key, day.isoformat())
        self.repository.save_note(day.isoformat(), "")

    def calculated(self, day: date) -> list[tuple[str, str]]:
        """What comes out of the values of the same day. Only the height may be from before."""
        sheet, before = self.sheet(day), self.before(day)
        height = sheet.get("height") or before.get("height", (day, 0))[1]
        weight, fat = sheet.get("weight"), sheet.get("fat")
        waist, hips = sheet.get("waist"), sheet.get("hips")
        folds = [value for key, value in sheet.items() if key.startswith("fold_")]
        found = []
        if weight and height:
            found.append(("IMC", number_text(_near(weight / (height / 100) ** 2, 1))))
        if weight and fat and "fat_mass" not in sheet:
            found.append(("Massa de gordura", f"{number_text(_near(weight * fat / 100, 1))} kg"))
        if weight and fat and "lean_mass" not in sheet:
            found.append(("Massa magra", f"{number_text(_near(weight * (100 - fat) / 100, 1))} kg"))
        if waist and hips:
            found.append(("Cintura dividida pelo quadril", number_text(_near(waist / hips, 2))))
        if waist and height:
            found.append(("Cintura dividida pela altura", number_text(_near(waist / height, 2))))
        if len(folds) > 1:
            found.append((f"Soma de {len(folds)} dobras", f"{number_text(_near(sum(folds), 1))} mm"))
        return found

    def changes(self, start: date, end: date) -> list[Change]:
        """Each measure taken in a period, against the last one before it or the first one in it."""
        before, history, found = self.before(start), self.history(), []
        for size in SIZES:
            inside = [item for item in history.get(size.key, []) if start <= item[0] <= end]
            if inside:
                first = before.get(size.key) or (inside[0] if len(inside) > 1 else None)
                found.append(Change(size, first, inside[-1]))
        return found

    # As text, for the agent.

    def day_lines(self, day: date) -> list[str]:
        sheet, note = self.sheet(day), self.notes().get(day)
        if not sheet and not note:
            return [f"Nenhuma avaliação em {day:%d/%m/%Y}."]
        lines = [f"Avaliação de {day:%d/%m/%Y}", *(item.text for item in self.changes(day, day))]
        lines += [f"{title}, calculado: {value}" for title, value in self.calculated(day)]
        return lines + ([f"Observações: {note}"] if note else [])

    def latest_lines(self) -> list[str]:
        """The newest value of everything, and the days of the assessments."""
        history, days = self.history(), self.days()
        if not days:
            return ["Nenhum dado do corpo ainda."]
        lines = []
        for size in SIZES:
            if values := history.get(size.key):
                change = Change(size, values[0] if len(values) > 1 else None, values[-1])
                lines.append(f"{change.text}, em {values[-1][0]:%d/%m/%Y}")
        if index := body_mass_index(history):
            lines.append(f"IMC, calculado: {number_text(index)}")
        shown = "; ".join(f"{day:%d/%m/%Y}" for day in days[:30])
        return [*lines, f"Dias com avaliação ({len(days)}): {shown}"]

    def measure_lines(self, name: str) -> list[str]:
        """Every value of one measure."""
        size = size_by_name(name)
        values = self.history().get(size.key, [])
        return [size.title, *(f"{day:%d/%m/%Y}: {size_text(size.key, value)}" for day, value in values)] if values else [f"{size.title}: nada anotado ainda."]


@dataclass(frozen=True, slots=True)
class Change:
    size: Size
    first: tuple[date, float] | None  # Nothing when it is the only value.
    last: tuple[date, float]

    @property
    def value(self) -> str:
        return size_text(self.size.key, self.last[1])

    @property
    def gain(self) -> str:
        """Without saying if it is good or bad: that depends on what the person wants."""
        return gain_text(self.size.key, self.first, self.last[1]) if self.first else ""

    @property
    def text(self) -> str:
        return f"{self.size.title}: {self.value}" + (f" ({self.gain})" if self.gain else "")


def gain_text(key: str, first: tuple[date, float], now: float) -> str:
    day, before = first
    if now == before:
        return f"igual a {day:%d/%m/%Y}"
    return f"{'+' if now > before else '−'}{size_text(key, abs(now - before))} desde {day:%d/%m/%Y}"


def size_by_name(name: str) -> Size:
    found = next((size for size in SIZES if fold(size.title) == fold(name.strip())), None)
    if not found:
        names = ". ".join(f"{title}: {', '.join(size.title for size in sizes)}" for title, sizes in PARTS)
        raise ValidationError(f"Não existe a medida “{name}”. As que existem são estas. {names}.")
    return found


def body_mass_index(history: History) -> float | None:
    """The BMI, from the newest height and weight."""
    if not history.get("height") or not history.get("weight"):
        return None
    return _near(history["weight"][-1][1] / (history["height"][-1][1] / 100) ** 2, 1)


def size_text(key: str, value: float) -> str:
    unit = BY_KEY[key].unit
    if unit == "nível":
        return f"nível {number_text(value)}"
    return number_text(value) + (unit if unit in "%°" else f" {unit}")


def _near(value: float, digits: int) -> float:
    """Halves go up, as on the phone."""
    return floor(value * 10**digits + 0.5) / 10**digits
