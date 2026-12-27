"""Protection tools used inside Taskfy: what each one is, how to use it, an exercise, and how to read its answer."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from taskfy.core.cyber.protection import Check
from taskfy.core.errors import ValidationError

LARGEST_LIST = 60


@dataclass(frozen=True)
class Defense:
    key: str
    name: str
    icon: str
    about: str
    steps: tuple[str, ...]
    exercise: tuple[str, ...]
    protects: str
    limits: str
    # An empty package means that the tool already comes with Windows.
    package: str = ""
    program: str = ""
    size: str = ""
    page: str = ""
    # The tools that look at a folder have this, and the exercise opens the first of these files to be changed.
    folder: bool = True
    files: dict[str, str] = field(default_factory=dict)
    internet: bool = False


RULE = """rule carta_falsa {
  meta:
    descricao = "Mensagem que tenta assustar para roubar a senha"
  strings:
    $susto = "conta foi bloqueada" nocase
  condition:
    any of them
}
"""

# Replaced by a made-up key when the exercise is created, so that no key-shaped text lives in the code.
FAKE_KEY = "{CHAVE}"

DEFENSES = (
    Defense(
        "defender", "Microsoft Defender", "shield",
        "O antivírus do Windows. Aqui ele examina só a pasta que você escolher, sem apagar nada.",
        ("Clique em Escolher pasta e aponte, por exemplo, Downloads.",
         "Espere. Uma pasta grande leva alguns minutos, e Parar interrompe.",
         "Se aparecer uma ameaça, não abra o arquivo. Vá em Segurança do Windows, Proteção contra vírus e ameaças, e "
         "remova por lá."),
        ("Examine a sua pasta Downloads.",
         "Escolha um programa que você baixou e use Pentest, Conferir arquivo, para ver quem o assinou.",
         "Explique a diferença: o antivírus procura o que já é conhecido como ruim, e a assinatura diz de quem o arquivo veio."),
        "Protege contra malware conhecido, que costuma chegar por anexo, programa pirata ou pendrive.",
        "Não achar nada não prova que o arquivo é seguro. Um malware novo pode ainda não ser conhecido.",
        page="https://learn.microsoft.com/defender-endpoint/command-line-arguments-microsoft-defender-antivirus",
    ),
    Defense(
        "updates", "Programas desatualizados", "restore",
        "Pergunta ao winget, o instalador do Windows, quais dos seus programas têm versão mais nova.",
        ("Clique em Ver agora.",
         "Comece pelos programas que abrem coisas da internet: navegador, leitor de PDF, Java, acesso remoto.",
         "Para atualizar, copie o comando que aparece no programa e cole no terminal do Windows."),
        ("Escolha um programa da lista e ache no site dele o que mudou na versão nova.",
         "Veja se a lista de mudanças fala em segurança ou em CVE, que é o número público de uma falha.",
         "Atualize esse programa e clique em Ver agora de novo. Ele deve sair da lista."),
        "Protege contra falhas já corrigidas. Muitos ataques usam falhas antigas em programas que ninguém atualizou.",
        "Só enxerga os programas que o winget conhece. Os outros você confere em cada um.",
        page="https://learn.microsoft.com/windows/package-manager/winget/upgrade", folder=False, internet=True,
    ),
    Defense(
        "yara", "YARA-X", "search",
        "Procura arquivos por regras que você escreve. É como quem analisa malware descreve uma família e a acha de novo. "
        "Foi feito pelo VirusTotal.",
        ("Uma regra tem duas partes: strings, o que procurar, e condition, quando isso conta como achado.",
         "nocase ignora maiúsculas. any of them aceita qualquer texto da lista, e all of them exige todos.",
         "Mude a regra na caixa de texto e clique em Rodar no exercício.",
         "Quando a regra estiver boa, use Escolher pasta para procurar numa pasta sua."),
        ("Rode a regra como está. A pasta do exercício tem duas mensagens falsas e uma normal, e a regra acha só uma falsa.",
         "Abra a pasta do exercício, leia premio.txt e acrescente em strings uma linha como $premio = \"voce ganhou\" nocase.",
         "Rode até achar as duas falsas sem marcar conversa.txt. Marcar a normal se chama falso positivo."),
        "Serve para achar no PC todos os arquivos parecidos com um que você já sabe que é ruim.",
        "A regra só acha o que descreve. Regra larga demais marca arquivo bom, e estreita demais deixa passar.",
        "VirusTotal.YARA-X", "yr.exe", "9 MB", "https://virustotal.github.io/yara-x/",
        files={
            "minha_regra.yar": RULE,
            "arquivos/aviso-do-banco.txt": "Prezado cliente, sua conta foi bloqueada. Confirme a senha em http://banco.invalid ainda hoje.\n",
            "arquivos/premio.txt": "Parabens! Voce ganhou um celular. Informe a senha do e-mail em http://premio.invalid para receber.\n",
            "arquivos/conversa.txt": "Oi! Paguei a conta de luz e comprei o presente da Ana. Ate sabado.\n",
        },
    ),
    Defense(
        "secrets", "Gitleaks", "copy",
        "Acha senhas, tokens e chaves esquecidos no meio do código. Use antes de publicar um projeto.",
        ("Clique em Escolher pasta e aponte um projeto seu.",
         "Cada achado diz o arquivo, a linha e o tipo. O segredo não aparece na tela.",
         "Se o segredo já foi publicado, apagar a linha não basta: troque a senha ou cancele o token no site que o criou."),
        ("Rode no exercício. O arquivo config.py tem um token inventado.",
         "Corrija: troque o texto do token por os.environ[\"MEU_TOKEN\"], que lê de fora do código, e acrescente import os no começo.",
         "Rode de novo. O achado deve sumir."),
        "Protege contra o vazamento de chaves no GitHub, onde robôs procuram por elas o tempo todo.",
        "Aqui ele olha os arquivos como estão hoje. Um segredo antigo pode continuar no histórico do git.",
        "Gitleaks.Gitleaks", "gitleaks.exe", "8 MB", "https://github.com/gitleaks/gitleaks",
        files={"config.py": f'usuario = "ana"\ntoken = "{FAKE_KEY}"\n'},
    ),
    Defense(
        "packages", "OSV-Scanner", "archive",
        "Confere se as bibliotecas de um projeto têm falhas conhecidas. É do Google e usa a base pública OSV.",
        ("Clique em Escolher pasta e aponte um projeto com requirements.txt, package-lock.json ou parecido.",
         "Ele envia à internet só o nome e a versão das bibliotecas, para osv.dev e deps.dev. O seu código não sai do PC.",
         "Comece pela gravidade mais alta. Acima de 7 é alta, e acima de 9 é crítica."),
        ("Rode no exercício. O requirements.txt pede versões antigas de duas bibliotecas.",
         "Procure cada uma em pypi.org, veja a versão atual e troque o número na caixa de texto.",
         "Rode de novo. Repare que algumas falhas eram de bibliotecas que vieram junto, sem você pedir."),
        "Protege contra falhas que entram no seu programa pelo código dos outros.",
        "Ter uma biblioteca com falha não prova que o seu programa é atacável, mas atualizar costuma ser mais barato que provar.",
        "Google.OSVScanner", "osv-scanner.exe", "64 MB", "https://google.github.io/osv-scanner/",
        files={"requirements.txt": "requests==2.19.0\njinja2==2.10\n"}, internet=True,
    ),
)


def by_key(key: str) -> Defense:
    return next(item for item in DEFENSES if item.key == key)


def guide(defense: Defense) -> list[tuple[str, str]]:
    def numbered(items: tuple[str, ...]) -> str:
        return "\n".join(f"{number}. {item}" for number, item in enumerate(items, 1))

    return [
        ("Para que serve", defense.protects),
        ("Como usar", numbered(defense.steps)),
        ("Exercício", numbered(defense.exercise)),
        ("O que ela não faz", defense.limits),
    ]


def shown_inside(text: str, folder: Path) -> str:
    """Paths start at the examined folder, with spaces between the parts so that long ones fit the window."""
    lines = []
    for line in text.split("\n"):
        for start in (str(folder).rstrip("\\/") + "\\", folder.as_posix().rstrip("/") + "/"):
            if line.startswith(start):
                line = line[len(start):].replace("\\", "/").replace("/", " › ")
        lines.append(line)
    return "\n".join(lines)


# Reading the answers


def _json(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        raise ValidationError("A ferramenta respondeu de um jeito que não entendi.") from error


def _limited(checks: list[Check]) -> list[Check]:
    hidden = len(checks) - LARGEST_LIST
    if hidden <= 0:
        return checks
    more = Check("more", "Há mais resultados", "unknown", f"{hidden} não aparecem aqui",
                 "Resolva os primeiros e rode de novo, ou escolha uma pasta menor.")
    return [*checks[:LARGEST_LIST], more]


IGNORES = Check(
    "secrets", "A pasta pede para esconder resultados", "warn", ".gitleaksignore",
    "Este arquivo diz ao Gitleaks quais segredos não mostrar. Pode ser um engano já conferido, ou algo escondido.",
    "Se a pasta não é sua, abra esse arquivo e veja o que ele esconde.",
)


def read_defender(code: int, text: str) -> list[Check]:
    if code == 0 and re.search(r"\bskipped\b|\bignorad[oa]s?\b", text, re.IGNORECASE):
        return [Check("defender", "O exame pode não ter sido completo", "unknown", "o Defender pulou uma parte",
                      "A pasta, ou algo nela, está na lista de exclusões do Windows, e o que está nessa lista não é olhado.",
                      "Veja as exclusões na Segurança do Windows e rode de novo.")]
    if code == 0:
        return [Check("defender", "Nenhuma ameaça encontrada", "ok", "o Defender examinou a pasta toda",
                      "Ele comparou os arquivos com o que conhece como ruim. Um malware novo pode passar.")]
    names = list(dict.fromkeys(re.findall(r"^Threat\s*:\s*(.+?)\s*$", text, re.MULTILINE)))
    # The same code 2 means a threat or a failure, and only a failure brings an error number.
    if code != 2 or (not names and "hr = 0x" in text):
        raise ValidationError("O Defender não terminou o exame. Veja se ele está ligado na Segurança do Windows.")
    files = list(dict.fromkeys(re.findall(r"^\s*(?:file|containerfile)\s*:\s*(.+?)\s*$", text, re.MULTILINE)))
    return [Check("defender", "Ameaça encontrada", "bad", "\n".join([*names, *files]) or text.strip()[-1500:],
                  "O Defender reconheceu este arquivo. Nada foi apagado, porque aqui ele só examina.",
                  "Não abra o arquivo. Remova pela Segurança do Windows.")]


def read_updates(_code: int, text: str) -> list[Check]:
    """winget has no format for programs, so the columns are found by the header above the dashes."""
    lines = [line.rsplit("\r", 1)[-1] for line in text.replace("\r\n", "\n").split("\n")]
    found: dict[str, Check] = {}
    starts: list[int] = []
    for number, line in enumerate(lines):
        if number + 1 < len(lines) and re.fullmatch(r"-{10,}\s*", lines[number + 1]):
            starts = [match.start() for match in re.finditer(r"\S+", line)]
            continue
        if len(starts) < 4:
            continue
        name, package, version, newer = (
            line[start:end].strip() for start, end in zip(starts[:4], [*starts[1:4], None], strict=True)
        )
        if not name or not newer or not re.fullmatch(r"[\w.+-]+", package) or "." not in package:
            continue
        found[package] = Check(
            package, name, "warn", f"{version} → {newer.split()[0]}\nwinget upgrade --id {package} -e",
            "Quando uma correção sai, todo mundo fica sabendo da falha, inclusive quem ataca.",
        )
    if not found:
        if any(re.fullmatch(r"-{10,}\s*", line) for line in lines):
            raise ValidationError("Não entendi a lista do winget.")
        return [Check("updates", "Tudo atualizado", "ok", "o winget não achou versão mais nova",
                      "Ele só enxerga os programas que conhece.")]
    return _limited(list(found.values()))


def read_yara(code: int, text: str) -> list[Check]:
    if code:
        raise ValidationError("A regra tem um erro. Confira aspas, chaves e os nomes que começam com $.")
    matches = _json(text).get("matches", [])
    if not matches:
        return [Check("yara", "Nada bateu com a regra", "unknown", "nenhum arquivo encontrado",
                      "Pode não haver nada, ou a regra pode estar estreita demais.")]
    return _limited([
        Check("yara", match["rule"], "warn", match["file"],
              "O arquivo cumpre a condição da regra. Leia o arquivo antes de concluir: pode ser falso positivo.")
        for match in matches
    ])


def read_secrets(code: int, text: str) -> list[Check]:
    if code:
        raise ValidationError("O Gitleaks não terminou. Confira se a pasta ainda existe.")
    leaks = _json(text) or []
    if not leaks:
        return [Check("secrets", "Nenhum segredo encontrado", "ok", "os arquivos de hoje estão limpos",
                      "Isso não vale para o histórico do git, que guarda as versões antigas.")]
    return _limited([
        Check("secrets", leak["RuleID"], "bad", f"{leak['File']}, linha {leak['StartLine']}",
              "Quem ler este arquivo pode usar a chave como se fosse você.",
              "Tire do código. Se já foi publicado, cancele a chave no site que a criou.")
        for leak in leaks
    ])


def read_packages(code: int, text: str) -> list[Check]:
    if code == 128:
        raise ValidationError("Não achei lista de bibliotecas nessa pasta, como requirements.txt ou package-lock.json.")
    if code not in {0, 1}:
        raise ValidationError("O OSV-Scanner não terminou. Veja se há internet.")
    worst: dict[tuple[str, str], tuple[float, dict[str, None]]] = {}
    for source in _json(text).get("results") or []:
        for package in source.get("packages") or []:
            about, groups = package["package"], package.get("groups") or []
            if not groups:
                continue
            place = (about["name"], about.get("version", ""))
            score, names = worst.get(place, (0.0, {}))
            for group in groups:
                aliases = [*(group.get("aliases") or []), *group["ids"]]
                names[next((name for name in aliases if name.startswith("CVE-")), group["ids"][0])] = None
                score = max(score, _score(group.get("max_severity")))
            worst[place] = (score, names)
    if not worst:
        return [Check("packages", "Nenhuma falha conhecida", "ok", "as bibliotecas estão limpas na base OSV",
                      "Rode de novo de tempos em tempos: falhas novas aparecem em versões que hoje estão limpas.")]
    checks = []
    for (name, version), (score, names) in sorted(worst.items(), key=lambda item: -item[1][0]):
        amount = "1 falha conhecida" if len(names) == 1 else f"{len(names)} falhas conhecidas"
        severity = f", gravidade até {score:g} de 10".replace(".", ",", 1) if score else ""
        some = ", ".join(list(names)[:4]) + (" e outras" if len(names) > 4 else "")
        checks.append(Check(
            "packages", f"{name} {version}".strip(), "bad" if score >= 7 else "warn", f"{amount}{severity}\n{some}",
            "O CVE é o número público da falha. Procure por ele em osv.dev para saber o que um atacante conseguiria.",
            f"Atualize {name}, teste o projeto e rode de novo.",
        ))
    return _limited(checks)


def _score(text) -> float:
    try:
        return float(text)
    except (TypeError, ValueError):
        return 0.0


READERS: dict[str, Callable[[int, str], list[Check]]] = {
    "defender": read_defender, "updates": read_updates, "yara": read_yara, "secrets": read_secrets, "packages": read_packages,
}
