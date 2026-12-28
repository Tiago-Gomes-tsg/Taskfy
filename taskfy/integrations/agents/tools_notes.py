"""The notes and the memory for the agents. They answer in small parts, because everything read is paid in tokens."""

from __future__ import annotations

from datetime import datetime

from taskfy.core.bases import Base, Shelf, as_text
from taskfy.core.errors import ValidationError
from taskfy.core.memory import FOLDER
from taskfy.core.vault import BASE, Vault
from taskfy.core.vault_text import outline
from taskfy.integrations.agents.tools_format import PART, flag, number, part, text, tool

TOOLS = [
    tool("buscar_notas", "Procura nas notas do usuário (Markdown, as mesmas do Obsidian). Responde o caminho, a seção e a "
         "linha encontrada, as melhores primeiro. Sem texto, mostra as mais recentes.", True,
         texto=text("Palavras que a nota deve ter. #assunto procura uma etiqueta"),
         limite=number("Quantas mostrar, até 20. O normal é 8")),
    tool("ler_nota", "Lê uma nota. Se só uma parte interessa, peça a seção: gasta menos.", True, ("nota",),
         nota=text("Caminho ou nome da nota"), secao=text("Título da seção, como mostrado por buscar_notas"),
         inicio=number("Posição em que a leitura começa, dita no fim da parte anterior")),
    tool("ligacoes_da_nota", "Mostra as notas ligadas a uma nota, nos dois sentidos.", True, ("nota",),
         nota=text("Caminho ou nome da nota")),
    tool("consultar_base", "Mostra uma Base: tabela pronta das notas com as propriedades delas, já filtrada. Gasta bem menos "
         "que ler as notas uma a uma. Sem base, lista as que existem.", True,
         base=text("Nome da base"), visao=text("Nome da visão. O normal é a primeira"),
         limite=number("Quantas linhas, até 100. O normal é 20")),
    tool("escrever_nota", "Cria, completa ou substitui uma nota em Markdown, com links [[assim]]. Um caminho terminado em "
         ".base cria uma Base do Obsidian, em YAML.", False, ("nota", "texto"),
         nota=text("Caminho da nota, como Ideias/App"), texto=text("Conteúdo"),
         modo=text("O que fazer se a nota existir", "criar", "acrescentar", "substituir")),
    tool("mudar_nome_da_nota", "Muda o nome ou a pasta de uma nota. Os links para ela são corrigidos.", False,
         ("nota", "novo_nome"), nota=text("Caminho atual"), novo_nome=text("Novo caminho, como Projetos/App")),
    tool("apagar_nota", "Manda uma nota para a lixeira da pasta de notas.", False, ("nota",), destructive=True,
         nota=text("Caminho da nota")),
    tool("lembrar", "Guarda na sua memória, para as próximas conversas, um assunto que o usuário contou ou decidiu. Um "
         "assunto por nota. Se ele já existe, é trocado, e a versão antiga vai para a lixeira.", False,
         ("assunto", "resumo", "texto"), assunto=text("Nome curto, como Projeto Taskfy"),
         resumo=text("Uma linha de até 160 letras, que você verá no começo de toda conversa"),
         texto=text("O que lembrar, em Markdown, com links [[assim]]"),
         completar=flag("Mantém o texto que já existe e acrescenta este no fim")),
    tool("esquecer", "Tira um assunto da sua memória.", False, ("assunto",), destructive=True,
         assunto=text("O assunto, como aparece na lista")),
]  # fmt: skip
TITLES = {
    "buscar_notas": "Procurar nas notas", "ler_nota": "Ler nota", "ligacoes_da_nota": "Ver ligações da nota",
    "consultar_base": "Consultar base", "escrever_nota": "Escrever nota", "mudar_nome_da_nota": "Mudar o nome da nota", "apagar_nota": "Apagar nota",
    "lembrar": "Guardar na memória", "esquecer": "Esquecer",
}  # fmt: skip
USUAL, MOST = 8, 20


class NoteTools:
    """Part of the ToolBox. The names of the methods are the names of the tools."""

    def _vault(self) -> Vault:
        if not (vault := self.services.agent_service.vault()):
            raise ValidationError("Nenhuma pasta de notas foi escolhida, ou ela saiu do lugar. O usuário escolhe na página Notas do Taskfy.")
        return vault

    def buscar_notas(self, texto: str = "", limite: int = USUAL) -> str:
        found = self._vault().search(texto, max(1, min(MOST, int(limite))))
        lines = [f"{hit.path}{f' > {hit.heading}' if hit.heading else ''}: {hit.line}" for hit in found]
        return "\n".join(lines) or "Nenhuma nota encontrada."

    def ler_nota(self, nota: str, secao: str = "", inicio: int = 0) -> str:
        found = self._vault().read(nota, secao)
        if not int(inicio) and len(found) > PART and (titles := outline(found)):
            return f"[Nota longa. Seções:\n{titles[:2000]}]\n\n{part(found, 0)}"
        return part(found, inicio) if found else "A nota está vazia."

    def ligacoes_da_nota(self, nota: str) -> str:
        vault = self._vault()
        path = vault.find(nota)
        lines = [f"Leva a: {item}" for item in vault.outgoing(path)[:50]]
        lines += [f"Citada em: {hit.path}: {hit.line}" for hit in vault.backlinks(path)[:50]]
        return "\n".join(lines) or "Nenhuma ligação."

    def consultar_base(self, base: str = "", visao: str = "", limite: int = 20) -> str:
        vault = self._vault()
        paths = sorted(vault.files((BASE,)), key=str.lower)
        if not base.strip():
            return "\n".join(path[: -len(BASE)] for path in paths) or "Nenhuma base ainda."
        wanted = base.strip().lower().removesuffix(BASE)
        names = [path[: -len(BASE)].lower() for path in paths]
        found = next((index for index, name in enumerate(names) if name == wanted), None)
        if found is None:
            found = next((index for index, name in enumerate(names) if name.endswith(f"/{wanted}")), None)
        if found is None:
            raise ValidationError(f"Base não encontrada: {base}")
        text = vault.exact(paths[found])
        opened = Base(text)
        views = [name.lower() for name in opened.names()]
        if visao.strip() and visao.strip().lower() not in views:
            raise ValidationError(f"Esta base não tem a visão “{visao}”. Ela tem: {', '.join(opened.names())}")
        notes = vault.index()
        shelf = Shelf(notes.values(), vault.created(notes) if "ctime" in text else None)
        table = opened.table(views.index(visao.strip().lower()) if visao.strip() else 0, shelf, datetime.now())
        others = f"\nVisões: {', '.join(opened.names())}" if len(views) > 1 and not visao.strip() else ""
        return as_text(table, max(1, min(100, int(limite)))) + others

    def escrever_nota(self, nota: str, texto: str, modo: str = "criar") -> str:
        if nota.strip().lower().endswith(BASE):
            if modo == "acrescentar":
                raise ValidationError("Uma base não é completada. Mande o texto inteiro, com substituir.")
            Base(texto)
        return f"Nota salva: {self._vault().write(nota, texto, modo)}"

    def mudar_nome_da_nota(self, nota: str, novo_nome: str) -> str:
        vault = self._vault()
        return f"A nota agora é {vault.rename(vault.find(nota), novo_nome)}"

    def apagar_nota(self, nota: str) -> str:
        vault = self._vault()
        path = vault.find(nota)
        vault.remove(path)
        return f"{path} foi para a lixeira da pasta de notas."

    def lembrar(self, assunto: str, resumo: str, texto: str, completar: bool = False) -> str:
        path = self.services.agent_service.memory.remember(assunto, resumo, texto, bool(completar))
        return f"Guardado: {path.removeprefix(f'{FOLDER}/')[:-3]}"

    def esquecer(self, assunto: str) -> str:
        self.services.agent_service.memory.forget(assunto)
        return "Esquecido. A nota foi para a lixeira da pasta de notas."
