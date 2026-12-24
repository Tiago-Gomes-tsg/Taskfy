"""What the health of a device means. The facts may come from any device, as plain JSON values."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from taskfy.core.time_utils import local_now, to_local

GIB = 1024**3
ORDER = {"bad": 0, "warn": 1, "ok": 2, "unknown": 3}


@dataclass(frozen=True)
class Check:
    key: str
    title: str
    state: str  # ok, warn, bad or unknown
    value: str
    advice: str = ""


COMPUTER_ONLY = {"antivirus", "firewall", "crashes", "devices"}


def evaluate(facts: dict, now: datetime | None = None) -> list[Check]:
    """Turn facts into checks, with what needs attention first. A missing fact is never called healthy."""
    phone = facts.get("kind") == "phone"
    checks = [
        *(_volume(item) for item in facts.get("volumes") or []),
        *(_disk(item) for item in facts.get("disks") or []),
        _memory(facts.get("memory")),
        *([_battery(facts["battery"])] if facts.get("battery") else []),
        _antivirus(facts.get("antivirus")),
        _firewall(facts.get("firewall")),
        _updates(facts.get("reboot_pending")),
        _uptime(facts.get("booted_at"), now or local_now(), phone),
        _crashes(facts.get("shutdowns"), facts.get("blue_screens")),
        _devices(facts.get("faulty_devices")),
    ]
    if phone:
        checks = [check for check in checks if check.key not in COMPUTER_ONLY]
    return sorted(checks, key=lambda check: ORDER[check.state])


def summary(checks: list[Check]) -> str:
    urgent = sum(check.state == "bad" for check in checks)
    attention = sum(check.state == "warn" for check in checks)
    parts = []
    if urgent:
        parts.append("1 problema" if urgent == 1 else f"{urgent} problemas")
    if attention:
        parts.append("1 ponto de atenção" if attention == 1 else f"{attention} pontos de atenção")
    if parts:
        return " e ".join(parts)
    return "Nenhum problema encontrado"


def _unknown(key: str, title: str) -> Check:
    return Check(key, title, "unknown", "não foi possível verificar")


def _volume(item: dict) -> Check:
    free, total = item["free"], max(1, item["total"])
    share = free / total
    state = "bad" if share < 0.05 else "warn" if share < 0.12 else "ok"
    advice = "Apague o que não usa ou mova arquivos para outro disco." if state != "ok" else ""
    value = f"{free / GIB:.0f} GB livres de {total / GIB:.0f} GB"
    return Check("storage", f"Espaço em {item['name'].rstrip(':')}", state, value, advice)


def _disk(item: dict) -> Check:
    title = f"Disco {item['name']}"
    health = str(item.get("health") or "").lower()
    if health not in {"healthy", "warning", "unhealthy"}:
        return _unknown("disk", title)
    if health == "healthy":
        return Check("disk", title, "ok", f"{item.get('kind') or 'Disco'} sem falhas")
    return Check(
        "disk",
        title,
        "bad" if health == "unhealthy" else "warn",
        "o próprio disco avisa que pode falhar",
        "Faça uma cópia dos seus arquivos agora e planeje a troca do disco.",
    )


def _memory(item: dict | None) -> Check:
    if not item:
        return _unknown("memory", "Memória")
    used = 100 * (1 - item["available"] / max(1, item["total"]))
    state = "bad" if used >= 95 else "warn" if used >= 85 else "ok"
    advice = "Feche programas que não está usando. Os que mais ocupam estão na lista ao lado." if state != "ok" else ""
    return Check("memory", "Memória", state, f"{used:.0f}% em uso de {item['total'] / GIB:.0f} GB", advice)


def _battery(item: dict) -> Check:
    design, full = item.get("design"), item.get("full")
    if not design or not full:
        return _unknown("battery", "Bateria")
    capacity = min(100, round(100 * full / design))
    state = "bad" if capacity < 50 else "warn" if capacity < 75 else "ok"
    advice = "Ela dura bem menos que uma nova. Considere trocar a bateria." if state != "ok" else ""
    return Check("battery", "Bateria", state, f"guarda {capacity}% do que guardava nova", advice)


def _antivirus(items: list[dict] | None) -> Check:
    if items is None:
        return _unknown("antivirus", "Antivírus")
    active = [item for item in items if item.get("enabled")]
    if not active:
        return Check("antivirus", "Antivírus", "bad", "nenhum ativo", "Ligue a proteção em Segurança do Windows.")
    names = ", ".join(item["name"] for item in active)
    if not any(item.get("updated") for item in active):
        return Check("antivirus", "Antivírus", "warn", f"{names}, desatualizado", "Atualize a proteção contra vírus.")
    return Check("antivirus", "Antivírus", "ok", f"{names}, ativo e atualizado")


def _firewall(profiles: dict | None) -> Check:
    if not profiles:
        return _unknown("firewall", "Firewall")
    names = {"Domain": "empresa", "Private": "rede particular", "Public": "rede pública"}
    off = [names.get(name, name) for name, enabled in profiles.items() if not enabled]
    if off:
        return Check("firewall", "Firewall", "bad", f"desligado em: {', '.join(off)}", "Ligue o firewall do Windows.")
    return Check("firewall", "Firewall", "ok", "ligado")


def _updates(pending: bool | None) -> Check:
    if pending is None:
        return _unknown("updates", "Atualizações")
    if pending:
        return Check("updates", "Atualizações", "warn", "esperando reinício", "Reinicie para terminar de instalar.")
    return Check("updates", "Atualizações", "ok", "nenhuma esperando reinício")


def _uptime(booted_at: str | None, now: datetime, phone: bool = False) -> Check:
    booted = to_local(booted_at)
    if not booted:
        return _unknown("uptime", "Ligado há")
    days = max(0, (now - booted).days)
    text = "menos de um dia" if not days else "1 dia" if days == 1 else f"{days} dias"
    if days >= 7:
        advice = "Use Reiniciar. Só desligar não basta, porque o Windows guarda parte do sistema."
        if phone:
            advice = "Reiniciar de vez em quando resolve lentidão e aplicativos travados."
        return Check("uptime", "Sem reiniciar há", "warn", text, advice)
    return Check("uptime", "Sem reiniciar há", "ok", text)


def _crashes(shutdowns: int | None, blue_screens: int | None) -> Check:
    if shutdowns is None or blue_screens is None:
        return _unknown("crashes", "Quedas em 30 dias")
    if not shutdowns and not blue_screens:
        return Check("crashes", "Quedas em 30 dias", "ok", "nenhuma")
    value = f"{shutdowns} desligamento(s) inesperado(s), {blue_screens} tela(s) azul(is)"
    state = "bad" if blue_screens >= 3 or shutdowns >= 5 else "warn"
    advice = "Falta de energia e botão de desligar também contam. Se não foi isso, faça os testes da aba Testes."
    return Check("crashes", "Quedas em 30 dias", state, value, advice)


def _devices(names: list[str] | None) -> Check:
    if names is None:
        return _unknown("devices", "Peças e drivers")
    if names:
        shown = ", ".join(names[:3]) + (f" e mais {len(names) - 3}" if len(names) > 3 else "")
        return Check("devices", "Peças e drivers", "warn", f"com erro: {shown}", "Atualize ou reinstale o driver.")
    return Check("devices", "Peças e drivers", "ok", "nenhum com erro")
