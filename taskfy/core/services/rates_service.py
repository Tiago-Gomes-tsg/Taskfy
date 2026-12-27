"""Selic, CDI, IPCA and savings, from the public series of the Central Bank of Brazil.

The address only has the number of the series and two dates: nothing about the person goes with it.
celular/src/taxas.js reads the same answer on the phone.
"""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services.money_service import ready
from taskfy.core.time_utils import local_today
from taskfy.integrations.world import client
from taskfy.integrations.world.client import OfflineError

ADDRESS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{series}/dados?formato=json&dataInicial={first}&dataFinal={last}"
SITE = "https://www3.bcb.gov.br/sgspub"
KEPT = "money.rates"
FRESH = 6 * 3600
WINDOW = timedelta(days=75)  # The inflation of a month comes out in the middle of the next one.
OFF = "As conexões externas estão desligadas em Configurações."


@dataclass(frozen=True, slots=True)
class Rate:
    key: str
    name: str
    unit: str
    about: str
    value: float
    day: str
    monthly: bool

    @property
    def text(self) -> str:
        return f"{self.value:.2f}".replace(".", ",") + "%" + (f" {self.unit}" if self.unit else "")

    @property
    def when(self) -> str:
        return f"{self.day[5:7]}/{self.day[:4]}" if self.monthly else f"{self.day[8:]}/{self.day[5:7]}/{self.day[:4]}"


def address(series: int, today: date) -> str:
    return ADDRESS.format(series=series, first=f"{today - WINDOW:%d/%m/%Y}", last=f"{today:%d/%m/%Y}")


def read(data: bytes | str, today: date) -> tuple[float, str]:
    """The newest value up to today. The target of the Selic comes with days ahead."""
    try:
        found = [("-".join(reversed(item["data"].split("/"))), float(item["valor"])) for item in json.loads(data)]
        day, value = max(pair for pair in found if pair[0] <= today.isoformat())
        date.fromisoformat(day)
        return value, day
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValidationError("O Banco Central respondeu de um jeito que o Taskfy não entende.") from exc


class RatesService:
    def __init__(self, settings):
        self.settings = settings

    def kept(self) -> tuple[list[Rate], float]:
        """The last ones that arrived, and when. They are also here without internet."""
        try:
            saved = json.loads(self.settings.get(KEPT) or "{}")
            values = saved.get("values", {})
            rates = [
                Rate(item["key"], item["name"], item["unit"], item["about"], float(values[item["key"]][0]),
                     str(values[item["key"]][1]), bool(item.get("monthly")))
                for item in ready()["rates"] if item["key"] in values
            ]  # fmt: skip
            return rates, float(saved.get("at", 0))
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            return [], 0.0

    def stale(self) -> bool:
        return not 0 <= time.time() - self.kept()[1] < FRESH

    def update(self) -> None:
        """Ask again. The rates that fail keep the last value, and the reason is raised at the end."""
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise ValidationError(OFF)
        today, wanted, problems = local_today(), ready()["rates"], []

        def ask(item: dict):
            try:
                return read(client.get(address(item["series"], today)), today)
            except TaskfyError as exc:
                problems.append(exc)
                return None

        with ThreadPoolExecutor(len(wanted)) as pool:
            answers = list(pool.map(ask, wanted))
        new = {item["key"]: answer for item, answer in zip(wanted, answers, strict=True) if answer}
        if new:
            rates, at = self.kept()
            values = {rate.key: (rate.value, rate.day) for rate in rates} | new
            self.settings.set(KEPT, json.dumps({"at": at if problems else time.time(), "values": values}))
        if problems:
            if isinstance(problems[0], OfflineError):
                raise OfflineError("Sem internet para ver as taxas.") from problems[0]
            raise ValidationError(f"O Banco Central não respondeu tudo. {problems[0]}") from problems[0]


def checked_text(at: float) -> str:
    return f"{datetime.fromtimestamp(at):%d/%m, às %H:%M}" if at else ""
