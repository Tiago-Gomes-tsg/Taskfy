"""Cleaning, room, tidying and use of the computer for the agents.

The agent only deletes what the page calls "Pode apagar", and the person sees the names before saying yes. What may be of
the person or of a project, the recycle bin, ending programs and the scripts are only on the page.
"""

from __future__ import annotations

import time
from pathlib import Path
from threading import Event

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import is_far
from taskfy.integrations.agents.tools_format import number, text, texts, tool
from taskfy.integrations.system import space
from taskfy.integrations.system.cleaner import BUSY, LOOK, SAFE
from taskfy.integrations.system.monitor import DetailedMonitor
from taskfy.integrations.system.places import size_text

SHOWN = 60
WAYS = {"tipo": "kind", "mes": "month"}
STATES = {SAFE: "pode apagar", LOOK: "só o usuário decide, na página Manutenção", BUSY: "em uso"}
_FOLDER = {
    "pasta": text("Caminho completo da pasta, como C:\\Users\\Nome\\Downloads"),
    "separar": text("Como separar. O normal é por tipo", *WAYS),
    "parados_ha": number("Só arquivos parados há tantos dias. 0 é todos"),
}
TOOLS = [
    tool("ver_limpeza", "Procura arquivos temporários, restos de programas e caches que ocupam espaço, com tamanho e se podem ser "
         "apagados. Pode levar minutos. Não apaga nada.", True),
    tool("limpar_disco", "Apaga de vez itens que ver_limpeza marcou como 'pode apagar'. Não vão para a Lixeira.", False, ("itens",), True,
         itens=texts("Nomes exatos dos itens, como em ver_limpeza", 200)),
    tool("ver_espaco", "Mostra as maiores pastas e arquivos de um disco ou pasta. Pode levar minutos em um disco inteiro.", True, ("pasta",),
         pasta=text("Caminho completo, como C:\\ ou C:\\Users\\Nome")),
    tool("ver_uso_do_computador", "Mostra o uso agora de processador, memória, placa de vídeo, discos e rede, e os programas que mais pesam.", True),
    tool("ver_organizacao", "Mostra para onde iriam os arquivos soltos de uma pasta se ela fosse organizada. Não muda nada.", True, ("pasta",), **_FOLDER),
    tool("organizar_pasta", "Move os arquivos soltos de uma pasta para subpastas por tipo ou por mês. Nada é apagado e dá para desfazer. "
         "Mostre antes o que ver_organizacao disse.", False, ("pasta",), **_FOLDER),
    tool("desfazer_organizacao", "Devolve ao lugar os arquivos da última pasta organizada.", False),
]  # fmt: skip
TITLES = {
    "ver_limpeza": "Ver o que dá para limpar", "limpar_disco": "Apagar arquivos temporários", "ver_espaco": "Ver o que ocupa espaço",
    "ver_uso_do_computador": "Ver o uso do computador", "ver_organizacao": "Ver como ficaria a pasta",
    "organizar_pasta": "Organizar a pasta", "desfazer_organizacao": "Desfazer a organização da pasta",
}  # fmt: skip


def _folder(path: str) -> Path:
    folder = Path(path.strip())
    if is_far(path.strip()) or not folder.is_absolute():
        raise ValidationError("Diga o caminho completo de uma pasta deste computador.")
    return folder


class CareTools:
    """Part of the ToolBox. The names of the methods are the names of the tools."""

    def ver_limpeza(self) -> str:
        self._junk = self.services.care_service.cleaner.scan()
        lines = [f"- {one.title}: {size_text(one.size)}, {STATES[one.state]}. {one.why}" for one in self._junk[:SHOWN]]
        if len(self._junk) > SHOWN:
            lines.append(f"(e mais {len(self._junk) - SHOWN})")
        safe = sum(one.size for one in self._junk if one.state == SAFE)
        return "\n".join([f"Podem ser apagados: {size_text(safe)}.", *lines]) if lines else "Nada para limpar."

    def limpar_disco(self, itens: list[str]) -> str:
        cleaner = self.services.care_service.cleaner
        if not getattr(self, "_junk", None):
            self._junk = cleaner.scan()
        freed, lines = 0, []
        for name in dict.fromkeys(itens):
            one = next((junk for junk in self._junk if junk.title == name), None)
            if not one or one.state != SAFE:
                lines.append(f"{name}: não está entre os que podem ser apagados.")
                continue
            try:
                freed += cleaner.remove(one)
                self._junk.remove(one)
            except ValidationError as exc:
                lines.append(str(exc))
        return "\n".join([f"{size_text(freed)} liberados.", *lines])

    def ver_espaco(self, pasta: str) -> str:
        found = space.scan(_folder(pasta), Event())
        folders = [f"- {path}: {size_text(size)}" for path, size in found.folders.get(found.root, [])[:25]]
        files = [f"- {item.path}: {size_text(item.size)}" for item in found.largest[:25]]
        return "\n".join([f"{found.root}: {size_text(found.size)}.", "Maiores pastas:", *folders, "Maiores arquivos:", *files])

    def ver_uso_do_computador(self) -> str:
        monitor = DetailedMonitor()
        try:
            monitor.read()
            time.sleep(1)
            now = monitor.read()
        finally:
            monitor.close()
        heavy = sorted(now.programs, key=lambda one: -one.memory)[:8] + sorted(now.programs, key=lambda one: -one.cpu)[:5]
        programs = [f"- {one.name}: {one.cpu:.1f}% do processador, {size_text(one.memory)}" for one in dict.fromkeys(heavy)]
        graphics = "" if now.graphics is None else f", placa de vídeo {now.graphics:.0f}%"
        return "\n".join([
            f"Processador {now.cpu:.0f}%, memória {now.memory:.0f}% de {size_text(now.memory_total)}{graphics}.",
            f"Discos: lê {size_text(now.read)}/s, grava {size_text(now.written)}/s. Rede: baixa {size_text(now.received)}/s, envia {size_text(now.sent)}/s.",
            *programs,
        ])  # fmt: skip

    def _moves(self, pasta: str, separar: str, parados_ha: int):
        if separar not in WAYS:
            raise ValidationError("Separe por tipo ou por mes.")
        folder = _folder(pasta)
        return folder, self.services.care_service.tidier.plan(folder, WAYS[separar], max(0, int(parados_ha)))

    def ver_organizacao(self, pasta: str, separar: str = "tipo", parados_ha: int = 0) -> str:
        _place, moves = self._moves(pasta, separar, parados_ha)
        lines = [f"- {move.source.name} vai para {move.target.parent.name}" for move in moves[:SHOWN]]
        more = [f"(e mais {len(moves) - SHOWN})"] if len(moves) > SHOWN else []
        return "\n".join([f"{len(moves)} arquivos mudariam de lugar.", *lines, *more])

    def organizar_pasta(self, pasta: str, separar: str = "tipo", parados_ha: int = 0) -> str:
        folder, moves = self._moves(pasta, separar, parados_ha)
        moved, failed = self.services.care_service.tidier.apply(folder, moves)
        return f"{moved} arquivos organizados." + (f" Não deu para mover: {', '.join(failed[:10])}." if failed else "")

    def desfazer_organizacao(self) -> str:
        back, failed = self.services.care_service.tidier.undo()
        return f"{back} arquivos voltaram." + (f" Não voltaram: {', '.join(failed[:10])}." if failed else "")
