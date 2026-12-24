"""What the protection of a device means, and why each point matters.

The facts are plain JSON values, so another device can send its own.
Antivirus, firewall and pending restarts belong to the health analysis in Ferramentas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from taskfy.core.time_utils import local_now, to_local

ORDER = {"bad": 0, "warn": 1, "ok": 2, "unknown": 3}


@dataclass(frozen=True)
class Check:
    key: str
    title: str
    state: str  # ok, warn, bad or unknown
    value: str
    why: str
    advice: str = ""


WHY = {
    "realtime": "O Defender olha cada arquivo na hora em que ele é aberto. Sem isso, um programa malicioso só é "
    "achado depois de já ter rodado. Os ataques chamam essa etapa de execução.",
    "tamper": "Depois de entrar, a primeira coisa que muitos malwares tentam é desligar o antivírus. Esta proteção "
    "impede que um programa faça isso, mesmo com poderes de administrador.",
    "pua": "Barra programas que não são vírus, mas instalam propaganda, mineradores ou barras no navegador. "
    "Costumam vir junto com instaladores baixados fora do site oficial.",
    "uac": "É a janela que escurece a tela e pede permissão. Ela separa o uso comum dos poderes de administrador. "
    "Sem ela, qualquer programa que você abrir pode mudar o sistema todo sem avisar.",
    "encryption": "Sem criptografia, quem pegar o computador ou tirar o disco lê tudo sem saber a sua senha do "
    "Windows. A senha protege a entrada, e a criptografia protege os dados.",
    "secure_boot": "O computador só inicia programas de partida assinados. Isso barra o bootkit, um malware que "
    "carrega antes do Windows e por isso consegue se esconder dele.",
    "memory_integrity": "Isola a parte do Windows que decide quais drivers podem rodar. Um truque comum, chamado "
    "BYOVD, é instalar um driver antigo com falha para ganhar controle do núcleo do sistema.",
    "rdp": "A Área de Trabalho Remota deixa controlar o PC pela rede. Exposta na internet, é um dos caminhos mais "
    "usados por ransomware, que testa senhas até uma funcionar.",
    "smb1": "É a versão antiga do compartilhamento de arquivos do Windows. O WannaCry se espalhou em 2017 por uma "
    "falha nela, chamada EternalBlue.",
    "guest": "A conta Convidado entra sem senha. Desligada, ninguém usa o PC sem uma conta de verdade.",
    "shares": "Uma pasta compartilhada pode ser lida por outros aparelhos da rede. É um dos primeiros lugares que "
    "alguém olha depois de entrar numa rede, em busca de senhas e documentos.",
    "network": "Em rede pública o Windows esconde o PC dos outros aparelhos. Em rede particular ele aceita ser "
    "achado. Marque como particular só a rede da sua casa.",
    "wifi": "É o que protege o que passa pelo ar. WEP e WPA antigos são quebrados em minutos, e uma rede aberta deixa "
    "qualquer um por perto captar o tráfego que não estiver criptografado.",
    "patches": "Boa parte dos ataques usa falhas que já têm correção. Quando a correção sai, os atacantes a estudam "
    "para atingir quem ainda não atualizou.",
    "hosts": "Este arquivo decide para onde um endereço leva antes de consultar a internet. Um malware pode usá-lo "
    "para mandar você a uma cópia falsa do banco. Programas de desenvolvimento também escrevem nele.",
    "listening": "Cada porta aberta para a rede é um programa esperando contato de outros aparelhos. É a superfície "
    "de ataque do PC: quanto menor, melhor. O firewall ainda pode barrar o contato.",
}


def evaluate(facts: dict, now: datetime | None = None) -> list[Check]:
    """Turn facts into checks, with what needs attention first. A missing fact is never called safe."""
    checks = [
        *_defender(facts.get("defender")),
        _uac(facts.get("uac")),
        _encryption(facts.get("encryption")),
        _switch(facts, "secure_boot", "Inicialização segura", "Ative Secure Boot na configuração da placa-mãe (UEFI)."),
        _switch(facts, "memory_integrity", "Integridade da memória", "Ligue em Segurança do Windows, Isolamento de núcleo."),
        _switch(facts, "rdp", "Área de Trabalho Remota", "Desligue se você não usa.", good=False),
        _switch(facts, "smb1", "Compartilhamento antigo (SMBv1)", "Desligue em Recursos do Windows.", good=False, state="bad"),
        _switch(facts, "guest", "Conta Convidado", "Desligue a conta Convidado.", good=False),
        _shares(facts.get("shares")),
        *([_network(facts["networks"])] if facts.get("networks") else []),
        *([_wifi(facts["wifi"])] if facts.get("wifi") else []),
        _patches(facts.get("last_patch"), now or local_now()),
        _hosts(facts.get("hosts")),
        _listening(facts.get("listening")),
    ]
    return sorted(checks, key=lambda check: ORDER[check.state])


def _check(key: str, title: str, state: str, value: str, advice: str = "") -> Check:
    return Check(key, title, state, value, WHY[key], "" if state in {"ok", "unknown"} else advice)


def _unknown(key: str, title: str) -> Check:
    return _check(key, title, "unknown", "não foi possível verificar")


def _switch(facts: dict, key: str, title: str, advice: str, *, good: bool = True, state: str = "warn") -> Check:
    value = facts.get(key)
    if value is None:
        return _unknown(key, title)
    end = "o" if key in {"pua", "smb1"} else "a"
    text = f"ligad{end}" if value else f"desligad{end}"
    return _check(key, title, "ok" if value is good else state, text, advice)


def _defender(item: dict | None) -> list[Check]:
    if not item:
        return [_unknown("realtime", "Proteção em tempo real")]
    if item.get("mode") != "Normal":
        # Another antivirus is in charge, and it does not tell Windows about these points.
        value = "outro antivírus está no comando"
        return [Check("realtime", "Proteção em tempo real", "unknown", value, WHY["realtime"])]
    advice = "Ligue em Segurança do Windows, Proteção contra vírus e ameaças."
    facts = {"realtime": item.get("realtime"), "tamper": item.get("tamper"), "pua": item.get("pua")}
    return [
        _switch(facts, "realtime", "Proteção em tempo real", advice, state="bad"),
        _switch(facts, "tamper", "Proteção contra violações", advice),
        _switch(facts, "pua", "Bloqueio de programas indesejados", "Ligue em Segurança do Windows, Controle de aplicativos."),
    ]


def _uac(item: dict | None) -> Check:
    title = "Aviso de administrador (UAC)"
    if not item or item.get("enabled") is None:
        return _unknown("uac", title)
    advice = "Suba o nível em Alterar configurações de Controle de Conta de Usuário."
    if not item["enabled"]:
        return _check("uac", title, "bad", "desligado", advice)
    if item.get("prompt") == 0:
        return _check("uac", title, "bad", "ligado, mas aceita tudo sem perguntar", advice)
    return _check("uac", title, "ok", "ligado")


def _encryption(status: int | None) -> Check:
    title = "Criptografia do disco do Windows"
    texts = {1: "ligada", 2: "desligada", 3: "sendo ligada", 4: "sendo desligada", 5: "suspensa", 6: "ligada e bloqueada"}
    if status not in texts:
        return _unknown("encryption", title)
    advice = "Ligue o BitLocker e guarde a chave de recuperação fora deste PC antes."
    return _check("encryption", title, "ok" if status in {1, 3, 6} else "warn", texts[status], advice)


def _shares(names: list[str] | None) -> Check:
    if names is None:
        return _unknown("shares", "Pastas compartilhadas")
    if not names:
        return _check("shares", "Pastas compartilhadas", "ok", "nenhuma")
    return _check("shares", "Pastas compartilhadas", "warn", _some(names), "Pare de compartilhar o que não usa.")


def _network(items: list[dict]) -> Check:
    private = [item["name"] for item in items if item.get("category") != "Public"]
    if private:
        value = f"{_some(private)} como particular"
        return _check("network", "Tipo da rede", "ok", value)
    return _check("network", "Tipo da rede", "ok", "pública, com o PC escondido")


def _wifi(authentication: str) -> Check:
    name = authentication.upper()
    if "WPA3" in name or "WPA2" in name:
        return _check("wifi", "Proteção do Wi-Fi", "ok", authentication)
    advice = "Mude o roteador para WPA2 ou WPA3. Fora de casa, evite entrar em contas nessa rede."
    return _check("wifi", "Proteção do Wi-Fi", "bad", authentication, advice)


def _patches(last: str | None, now: datetime) -> Check:
    title = "Última correção do Windows"
    moment = to_local(last)
    if not moment:
        return _unknown("patches", title)
    days = max(0, (now - moment).days)
    text = "hoje" if not days else "ontem" if days == 1 else f"há {days} dias"
    # Microsoft publishes fixes every month.
    state = "bad" if days > 90 else "warn" if days > 45 else "ok"
    return _check("patches", title, state, text, "Procure atualizações no Windows Update.")


def _hosts(entries: list[str] | None) -> Check:
    title = "Desvios no arquivo hosts"
    if entries is None:
        return _unknown("hosts", title)
    if not entries:
        return _check("hosts", title, "ok", "nenhum")
    return _check("hosts", title, "warn", _some(entries), "Confira se você ou um programa seu criou cada um.")


def _listening(items: list[dict] | None) -> Check:
    title = "Portas abertas para a rede"
    if items is None:
        return _unknown("listening", title)
    if not items:
        return _check("listening", title, "ok", "nenhuma")
    ports = sorted({item["port"] for item in items})
    risky = sorted({item["port"] for item in items} & {21, 23, 2323, 5900, 5938, 7070, 3389, 1433, 3306, 5432, 6379, 27017, 9200, 2375})
    count = "1 porta" if len(ports) == 1 else f"{len(ports)} portas"
    if risky:
        advice = "São acesso remoto ou bancos de dados. Confira em Pentest, Conexões deste PC, qual programa é."
        return _check("listening", title, "warn", f"{count}, com atenção para {_some([str(port) for port in risky])}", advice)
    return _check("listening", title, "ok", f"{count}, nenhuma de acesso remoto ou banco de dados")


def _some(names: list[str]) -> str:
    return ", ".join(names[:3]) + (f" e mais {len(names) - 3}" if len(names) > 3 else "")
