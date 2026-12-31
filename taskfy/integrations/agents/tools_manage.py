"""What the screens change and the other tools do not: editing what exists, the shelf, anime, the profile and the conversations.

`tests/test_agent_reach.py` compares the services with the tools, and holds the list of what stays with the person.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from taskfy.core.cyber import lessons
from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.recurrence import RECURRENCE_LABELS
from taskfy.core.services.money_service import categories, money_text
from taskfy.core.services.worth_service import kinds as worth_kinds
from taskfy.core.shelf import CATEGORIES
from taskfy.core.statement import parse_cents, read_statement
from taskfy.core.text import fold
from taskfy.core.time_utils import end_of_day, format_moment
from taskfy.integrations.agents.tools_format import flag, number, text, texts, tool
from taskfy.integrations.agents.tools_more import EVERY, PLACES, _named, _short, only
from taskfy.link.library import safe_name

EDITABLE = ("categoria", "prioridade", "caderno", "baralho", "livro", "anime", "conquista")
MONEY = ("lancamento", "conta", "meta", "guardado", "lugar", "movimento")
FORMATS = ("epub", "pdf", "cbz")  # What the shelf opens, the best one first.
SHARED = "Nome completo do arquivo, como em buscar_arquivos"

TOOLS = [
    tool("duplicar_tarefa", "Cria uma cópia de uma tarefa.", False, ("id",), id=number("Id mostrado por listar_tarefas")),
    tool("editar_item", "Muda o nome e outros dados de uma categoria, prioridade, Caderno, baralho, livro ou anime, ou marca uma conquista. Só o que vier muda.",
         False, ("tipo", "nome"), tipo=text("O que é", *EDITABLE), nome=text("Nome de agora"), novo_nome=text("Novo nome ou título"),
         cor=text("De categoria ou prioridade, em hexadecimal, como #FF79A8"), importancia=number("De uma prioridade. A maior vem primeiro"),
         descricao=text("De uma prioridade ou baralho"), posicao=number("De categoria ou prioridade: lugar na lista, a partir de 1"),
         autor=text("De um livro"), favorito=flag("De um livro"), estante=text("De um livro: a pasta dele", *CATEGORIES.values()),
         colecao=text("De um livro: a coleção dentro da pasta, como o nome de uma série. Vazio tira"), arquivado=flag("De um livro: verdadeiro tira da Estante, sem apagar"),
         episodios=number("De um anime de serviço oficial: quantos episódios tem"),
         conquistada=flag("De uma conquista marcada à mão: a pessoa conseguiu")),
    tool("editar_financas", "Corrige algo já anotado em Finanças ou no Patrimônio. Só o que vier muda. Não move dinheiro.", False, ("tipo", "nome"),
         tipo=text("lugar é um lugar ou bem do Patrimônio, e movimento é o dinheiro que entrou nele ou saiu dele. guardado é o de uma meta", *MONEY),
         nome=text("Nome de agora. De um guardado, o da meta; de um movimento, o do lugar"),
         id=number("De um lancamento ou guardado, como em ver_financas; de um movimento, como em ver_patrimonio"),
         novo_nome=text("Novo nome"), valor=text("Novo valor em reais. Negativo é gasto, retirada ou saída"),
         dia=text("Novo dia ou vencimento, como 2026-12-24"), categoria=text("Categoria", *categories()),
         repete=text("De uma conta", *EVERY), vezes=number("De uma conta: quantas faltam. 0 é sem fim"),
         descricao=text("De um guardado ou movimento"), tipo_de_lugar=text("De um lugar", *(item["name"] for item in worth_kinds())),
         banco=text("De um lugar"), detalhe=text("De um lugar"),
         onde=text("De uma meta: o lugar onde está o que ela já tem sem lugar. De um guardado: onde ele fica"),
         prazo=text("De uma meta de juntar: até que dia ter tudo, como 2027-06-30. nenhum tira o prazo")),
    tool("importar_extrato", "Traz para Finanças os lançamentos de um extrato OFX ou CSV das pastas compartilhadas. O que já está lá não se repete.",
         False, ("arquivo",), arquivo=text(SHARED), inverter=flag("Verdadeiro se no arquivo os gastos são positivos")),
    tool("buscar_no_catalogo", "Procura livros, mangás e HQs nos catálogos livres da Estante. Sem catalogo, lista os catálogos.", True, online=True,
         catalogo=text("Nome do catálogo"), busca=text("Título ou autor. Vazio mostra o começo dele")),
    tool("adicionar_a_estante", "Põe um livro ou HQ na Estante: um arquivo EPUB, PDF, CBZ ou CBR das pastas compartilhadas, ou um título achado por buscar_no_catalogo, que é baixado.",
         False, online=True, arquivo=text(SHARED), catalogo=text("Nome do catálogo"), titulo=text("Título completo, como em buscar_no_catalogo"),
         colecao=text("De um arquivo: a coleção em que ele entra, como o nome de uma série")),
    tool("adicionar_catalogo", "Adiciona à Estante um catálogo OPDS aberto, sem cadastro.", False, ("endereco",), online=True,
         endereco=text("Endereço do catálogo"), nome=text("Nome. Vazio usa o dele")),
    tool("adicionar_anime", "Adiciona um anime: playlist ou vídeo do YouTube, página de um serviço oficial ou pasta deste computador. "
         "Sem endereço, lista os prontos.", False, online=True, endereco=text("Endereço https ou caminho da pasta")),
    tool("atualizar_anime", "Procura episódios novos de um anime.", False, ("id",), online=True, id=number("Id mostrado por listar_animes")),
    tool("guardar_material", "Copia arquivos para um curso da pasta de materiais, criado se não existir. Os originais ficam onde estão.",
         False, ("curso",), curso=text("Nome do curso"), arquivos=texts(SHARED)),
    tool("mudar_perfil", "Muda o nome ou a foto da pessoa no Taskfy.", False, nome=text("Novo nome"),
         foto=text("Imagem das pastas compartilhadas, com o nome completo"), tirar_foto=flag("Verdadeiro para ficar sem foto")),
    tool("ver_conversas", "Lista os projetos e as conversas com a IA no Taskfy, só com os nomes.", True),
    tool("organizar_conversa", "Muda o nome de uma conversa com a IA, ou o projeto em que ela está. Um projeto que não existe é criado.",
         False, ("id",), id=number("Id mostrado por ver_conversas"), nome=text("Novo nome"),
         projeto=text("Nome do projeto, ou nenhum para tirar do projeto")),
    tool("conferir_arquivo", "Confere a assinatura e a identidade de um arquivo das pastas compartilhadas. Não abre nem envia o arquivo.", True,
         ("arquivo",), arquivo=text(SHARED)),
    tool("estudo_de_ciberseguranca", "Mostra as lições de Cibersegurança e o que já foi aprendido, marca uma lição ou cria os cartões delas.",
         False, licao=text("Nome da lição"), aprendida=flag("Falso para desmarcar"), criar_cartoes=flag("Cria o baralho das lições")),
]  # fmt: skip
TITLES = {
    "duplicar_tarefa": "Duplicar uma tarefa", "editar_item": "Mudar um item", "editar_financas": "Corrigir Finanças",
    "importar_extrato": "Importar um extrato", "buscar_no_catalogo": "Procurar nos catálogos da Estante",
    "adicionar_a_estante": "Pôr um livro na Estante", "adicionar_catalogo": "Adicionar um catálogo",
    "adicionar_anime": "Adicionar um anime", "atualizar_anime": "Procurar episódios novos",
    "guardar_material": "Guardar material de um curso", "mudar_perfil": "Mudar o perfil", "ver_conversas": "Ver as conversas",
    "organizar_conversa": "Organizar uma conversa", "conferir_arquivo": "Conferir um arquivo",
    "estudo_de_ciberseguranca": "Estudo de Cibersegurança",
}  # fmt: skip


def deadline(value: str) -> str | None:
    """AAAA-MM-DD is the end of that day. Empty takes the deadline out."""
    if not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValidationError("O prazo precisa ser AAAA-MM-DD ou AAAA-MM-DDTHH:MM.") from exc
    moment = moment.astimezone() if "T" in value or " " in value.strip() else end_of_day(moment.date())
    return moment.isoformat(timespec="seconds")


def task_changes(prazo: str | None, repete: str | None) -> dict:
    """The deadline and the repetition, as the task dialog saves them."""
    changes: dict[str, object] = {}
    if prazo is not None:
        due = deadline(prazo)
        changes |= {"due_type": "datetime" if due else "none", "due_datetime": due, "end_datetime": None}
    if repete is not None:
        if repete != "nunca" and repete not in RECURRENCE_LABELS:
            raise ValidationError(f"Repetição: nunca, {', '.join(RECURRENCE_LABELS)}.")
        changes["recurrence_rule"] = None if repete == "nunca" else repete
    return changes


def _category(name: str) -> str:
    found = next((key for key, title in CATEGORIES.items() if fold(title) == fold(name.strip())), None)
    if not found:
        raise ValidationError(f"Pastas da Estante: {', '.join(CATEGORIES.values())}.")
    return found


def _by_id(items: list, wanted: int | None, what: str):
    found = next((item for item in items if item.id == int(wanted or 0)), None)
    if not found:
        raise NotFoundError(f"Não existe {what} com esse id.")
    return found


class ManageTools:
    """Part of the ToolBox. The names of the methods are the names of the tools."""

    def duplicar_tarefa(self, id: int) -> str:  # noqa: A002
        task = self.services.task_service.duplicate_task(int(id))
        return f"Tarefa {task.id} criada: {task.title}"

    def editar_item(self, tipo: str, nome: str, **fields) -> str:
        allowed = {
            "categoria": {"cor", "posicao"}, "prioridade": {"cor", "importancia", "descricao", "posicao"}, "caderno": set(),
            "baralho": {"descricao"}, "livro": {"autor", "favorito", "estante", "colecao", "arquivado"}, "anime": {"episodios"},
            "conquista": {"conquistada"},
        }  # fmt: skip
        if tipo not in allowed:
            raise ValidationError(f"Tipos: {', '.join(allowed)}.")
        if wrong := set(fields) - allowed[tipo] - {"novo_nome"}:
            raise ValidationError(f"{tipo} não tem {', '.join(sorted(wrong))}.")
        if not fields:
            raise ValidationError("Diga o que mudar.")
        name = getattr(self, f"_edit_{tipo}")(nome, fields)
        return f"Mudado: {name}"

    def _edit_categoria(self, name: str, fields: dict) -> str:
        service = self.services.category_service
        item = only(name, service.list_categories(), _named, "Categoria")
        changed = service.update_category(item.id, fields.get("novo_nome", item.name), fields.get("cor", item.color), item.icon_name)
        if "posicao" in fields:
            service.reorder(self._order(service.list_categories(), item.id, fields["posicao"]))
        return changed.name

    def _edit_prioridade(self, name: str, fields: dict) -> str:
        service = self.services.priority_service
        item = only(name, service.list_priorities(), _named, "Prioridade")
        changed = service.update_priority(
            item.id, fields.get("novo_nome", item.name), fields.get("cor", item.color), int(fields.get("importancia", item.weight)),
            fields.get("descricao", item.description), item.icon_name,
        )  # fmt: skip
        if "posicao" in fields:
            service.reorder(self._order(service.list_priorities(), item.id, fields["posicao"]))
        return changed.name

    @staticmethod
    def _order(items: list, item_id: int, place: int) -> list[int]:
        order = [item.id for item in items if item.id != item_id]
        order.insert(max(0, int(place) - 1), item_id)
        return order

    def _edit_caderno(self, name: str, fields: dict) -> str:
        service = self.services.notebook_service
        item = only(name, service.list_notebooks(), _named, "Caderno")
        service.rename(item.id, fields["novo_nome"])
        return service.get(item.id).name

    def _edit_baralho(self, name: str, fields: dict) -> str:
        service = self.services.flashcard_service
        item = only(name, service.list_decks(), _named, "Baralho")
        return service.update_deck(item.id, fields.get("novo_nome", item.name), fields.get("descricao", item.description)).name

    def _edit_livro(self, name: str, fields: dict) -> str:
        service = self.services.book_service
        item = only(name, service.list_books(), lambda book: book.title, "Livro")
        if "novo_nome" in fields or "autor" in fields:
            item = service.update_metadata(item.id, fields.get("novo_nome", item.title), fields.get("autor", item.author))
        if "favorito" in fields and bool(fields["favorito"]) != bool(item.favorite):
            service.toggle_favorite(item.id)
        if "estante" in fields or "colecao" in fields:
            category = _category(fields["estante"]) if "estante" in fields else None
            service.place([item.id], category=category, collection=fields.get("colecao"))
        if fields.get("arquivado"):
            service.archive(item.id)
        return item.title

    def _edit_anime(self, name: str, fields: dict) -> str:
        service = self.services.anime_service
        item = only(name, service.list_series(), lambda series: series.title, "Anime")
        if "novo_nome" in fields:
            service.rename(item.id, fields["novo_nome"])
        if "episodios" in fields:
            service.set_episode_count(item.id, int(fields["episodios"]))
        return service.get(item.id).title

    def _edit_conquista(self, name: str, fields: dict) -> str:
        service = self.services.achievement_service
        item = only(name, [goal for goal in service.goals() if not goal.earned_at], lambda goal: goal.title, "Conquista")
        if not fields.get("conquistada"):
            raise ValidationError("Para desfazer uma conquista, use desfazer_conquista.")
        service.give(item.id)
        return item.title

    # Money

    def editar_financas(self, tipo: str, nome: str, id: int | None = None, valor: str | None = None, **fields) -> str:  # noqa: A002
        allowed = {
            "lancamento": {"novo_nome", "dia", "categoria"}, "conta": {"novo_nome", "dia", "categoria", "repete", "vezes"},
            "meta": {"novo_nome", "categoria", "onde", "prazo"}, "guardado": {"dia", "descricao", "onde"},
            "lugar": {"novo_nome", "tipo_de_lugar", "banco", "detalhe"}, "movimento": {"dia", "descricao"},
        }  # fmt: skip
        if tipo not in allowed:
            raise ValidationError(f"Tipos: {', '.join(allowed)}.")
        if wrong := set(fields) - allowed[tipo] | ({"valor"} if tipo == "lugar" and valor is not None else set()):
            raise ValidationError(f"{tipo} não tem {', '.join(sorted(wrong))}. Para quanto vale um lugar, use atualizar_patrimonio.")
        cents = parse_cents(valor) if valor is not None and str(valor).strip() else None
        if cents is None and not fields:
            raise ValidationError("Diga o que mudar.")
        return getattr(self, f"_money_{tipo}")(nome, id, cents, fields)

    def _money_lancamento(self, name: str, entry_id: int | None, cents: int | None, fields: dict) -> str:
        money = self.services.money_service
        before = money.entry(int(entry_id or 0))
        self._same(name, before.title)
        money.save_entry(
            fields.get("novo_nome", before.title), before.cents if cents is None else cents, fields.get("dia", before.day),
            fields.get("categoria", before.category), before.id,
        )  # fmt: skip
        now = money.entry(before.id)
        return f"Lançamento mudado: {now.title}, {money_text(now.cents)}, em {now.day}, {now.category}"

    def _money_conta(self, name: str, _id: int | None, cents: int | None, fields: dict) -> str:
        money = self.services.money_service
        before = only(name, money.bills(), lambda item: item.title, "Conta")
        repeats = fields.get("repete")
        if repeats is not None and repeats not in EVERY:
            raise ValidationError(f"Repetição: {', '.join(EVERY)}.")
        money.save_bill(
            fields.get("novo_nome", before.title), before.cents if cents is None else abs(cents), fields.get("dia", before.due),
            before.repeats if repeats is None else EVERY[repeats], int(fields.get("vezes", before.times)),
            fields.get("categoria", before.category), before.id,
        )  # fmt: skip
        now = money.bill(before.id)
        return f"Conta mudada: {now.title}, vence em {now.due}" + (f", {money_text(now.cents)}" if now.cents else "")

    def _money_meta(self, name: str, _id: int | None, cents: int | None, fields: dict) -> str:
        money = self.services.money_service
        before = only(name, [item.goal for item in money.goals()], _named, "Meta")
        due = fields.get("prazo", before.due).strip()
        if before.kind == "limit" and due:
            raise ValidationError("Só uma meta de juntar tem prazo.")
        if cents is not None or {"novo_nome", "categoria", "prazo"} & set(fields):
            money.save_goal(
                before.kind, before.cents if cents is None else cents, fields.get("novo_nome", before.name),
                fields.get("categoria", before.category), before.id, "" if fold(due) == "nenhum" else due,
            )  # fmt: skip
        if "onde" in fields:
            money.place_goal(before.id, self._money_place(fields["onde"]).id)
        now = next(item for item in money.goals() if item.goal.id == before.id)
        return f"Meta mudada: {now.goal.name}, {money_text(now.cents)} de {money_text(now.goal.cents)}"

    def _money_guardado(self, name: str, saving_id: int | None, cents: int | None, fields: dict) -> str:
        money = self.services.money_service
        goal = only(name, [item.goal for item in money.goals()], _named, "Meta")
        before = _by_id(money.savings(goal.id), saving_id, "valor guardado")
        place = self._money_place(fields["onde"]).id if "onde" in fields else before.place_id
        now = money.put_in_goal(
            goal.id, before.cents if cents is None else cents, fields.get("descricao", before.note), fields.get("dia", before.day),
            place, bool(before.counted) and not place, before.id,
        )  # fmt: skip
        return f"{goal.name}: {money_text(now)} de {money_text(goal.cents)}"

    def _money_lugar(self, name: str, _id: int | None, _cents: int | None, fields: dict) -> str:
        worth = self.services.worth_service
        before = self._money_place(name, goods=True)
        kind = fields.get("tipo_de_lugar")
        if kind is not None and fold(kind) not in PLACES:
            raise ValidationError(f"Tipos: {', '.join(item['name'] for item in worth_kinds())}.")
        worth.save_place(
            fields.get("novo_nome", before.name), PLACES[fold(kind)] if kind else before.kind, fields.get("banco", before.bank),
            fields.get("detalhe", before.detail), before.id,
        )  # fmt: skip
        return f"Mudado: {worth.one(before.id).place.name}"

    def _money_movimento(self, name: str, move_id: int | None, cents: int | None, fields: dict) -> str:
        worth = self.services.worth_service
        place = self._money_place(name, goods=True)
        before = next((step for step in worth.one(place.id).steps if step.move_id and step.move_id == move_id), None)
        if not before:
            raise NotFoundError("Não existe movimento com esse id neste lugar.")
        now = worth.save_move(
            place.id, before.kind, before.cents if cents is None else cents, fields.get("descricao", before.note),
            fields.get("dia", before.day), before.move_id,
        )  # fmt: skip
        return f"{place.name}: {money_text(now)}"

    def _money_place(self, name: str, *, goods: bool = False):
        held = self.services.worth_service.held()
        return only(name, [item.place for item in held if goods or item.kind["group"] != "goods"], _named, "Lugar")

    @staticmethod
    def _same(name: str, title: str) -> None:
        """Who approves reads the name, so it has to be the one of the id."""
        if fold(name.strip()) != fold(title):
            raise ValidationError(f"Este id é de “{title}”. Confira antes.")

    def importar_extrato(self, arquivo: str, inverter: bool = False) -> str:
        path = self._shared_file(arquivo)
        if path.suffix.lower() not in (".ofx", ".csv"):
            raise ValidationError("O extrato precisa ser um arquivo OFX ou CSV.")
        try:
            found = read_statement(path.read_bytes())
        except OSError as exc:
            raise ValidationError("Não consegui ler esse arquivo.") from exc
        result = self.services.money_service.import_lines(found.lines, bool(inverter))
        hint = " Os gastos parecem positivos no arquivo: confira com a pessoa se era para inverter." if found.inverted and not inverter else ""
        return f"{result.added} lançamentos novos de {len(found.lines)} no arquivo.{hint}"

    # Shelf and anime

    def _catalog(self, name: str):
        return only(name, self.services.reading_service.list_repositories(), _named, "Catálogo")

    def _titles(self, catalog, wanted: str) -> list:
        """What the catalog answers. One that has no search of its own is filtered here."""
        service = self.services.reading_service
        feed = service.open_feed(catalog.id)
        if not wanted.strip():
            return [item for item in feed.entries if item.downloads or item.pages_url]
        if feed.search_url:
            feed = service.search(catalog.id, feed.search_url, wanted)
            return [item for item in feed.entries if item.downloads or item.pages_url]
        words = fold(wanted).split()
        return [item for item in feed.entries if (item.downloads or item.pages_url) and all(word in fold(f"{item.title} {item.author}") for word in words)]

    def buscar_no_catalogo(self, catalogo: str = "", busca: str = "") -> str:
        if not catalogo.strip():
            return "\n".join(item.name for item in self.services.reading_service.list_repositories()) or "Nenhum catálogo na Estante."
        found = self._titles(self._catalog(catalogo), busca)
        lines = [f"{item.title}" + (f", de {item.author}" if item.author else "") for item in found]
        return _short(lines, "Nada encontrado neste catálogo.")

    def adicionar_a_estante(self, arquivo: str = "", catalogo: str = "", titulo: str = "", colecao: str = "") -> str:
        if arquivo.strip():
            return f"Na Estante: {self.services.book_service.import_book(self._shared_file(arquivo), collection=colecao).title}"
        if not (catalogo.strip() and titulo.strip()):
            raise ValidationError("Diga o arquivo, ou o catálogo e o título.")
        service, catalog = self.services.reading_service, self._catalog(catalogo)
        found = self._titles(catalog, titulo) or [item for item in self._titles(catalog, "") if fold(titulo) in fold(item.title)]
        entry = only(titulo, found, lambda item: item.title, "Título")
        best = sorted((item for item in entry.downloads if item.kind in FORMATS), key=lambda item: FORMATS.index(item.kind))
        if not best and not entry.pages_url:
            raise ValidationError("Este título não tem um formato que a Estante abre.")
        book = service.download(catalog.id, entry, best[0]) if best else service.read_online(catalog.id, entry)
        return f"Na Estante: {book.title}, com o id {book.id}"

    def adicionar_catalogo(self, endereco: str, nome: str = "") -> str:
        return f"Catálogo adicionado: {self.services.reading_service.add_repository(endereco, nome).name}"

    def adicionar_anime(self, endereco: str = "") -> str:
        service = self.services.anime_service
        if not endereco.strip():
            ready = [f"{name} ({about}): {address}" for name, address, about in service.missing_ready()]
            return _short(ready, "Todos os prontos já estão na lista.")
        return "Adicionado: " + "; ".join(f"{item.id}. {item.title}" for item in service.add(endereco))

    def atualizar_anime(self, id: int) -> str:  # noqa: A002
        service = self.services.anime_service
        before = service.get(int(id)).episode_count
        service.refresh(int(id))
        now = service.get(int(id))
        return f"{now.title}: {now.episode_count} episódios, {max(0, now.episode_count - before)} novos."

    # Study

    def guardar_material(self, curso: str, arquivos: list[str] | None = None) -> str:
        service = self.services.material_service
        paths = [self._shared_file(name) for name in arquivos or []]  # Every one is found before anything is made.
        known = next((course for course, _items in service.courses() if course and fold(course) == fold(curso.strip())), "")
        name = known or safe_name(" ".join(curso.split()))
        if not curso.strip():
            raise ValidationError("Diga o nome do curso.")
        root = service.folder()
        if not known and not (root and (root / name).is_dir()):
            service.new_course(name)
        copied = service.add_files(name, paths) if paths else 0
        service.scan()
        return f"Curso {name}: {copied} {'arquivo copiado' if copied == 1 else 'arquivos copiados'}."

    def estudo_de_ciberseguranca(self, licao: str = "", aprendida: bool = True, criar_cartoes: bool = False) -> str:
        service, done = self.services.security_service, []
        if criar_cartoes:
            done.append(f"{service.add_cards()} cartões novos no baralho {lessons.DECK}.")
        if licao.strip():
            lesson = only(licao, list(lessons.LESSONS), lambda item: item.title, "Lição")
            service.set_learned(lesson.key, bool(aprendida))
            done.append(f"{lesson.title}: {'aprendida' if aprendida else 'não aprendida'}.")
        if done:
            return " ".join(done)
        learned = service.learned()
        solved = f"Desafios resolvidos: {len(service.solved())} de {len(lessons.CHALLENGES)}"
        return "\n".join([*(f"[{'x' if item.key in learned else ' '}] {item.title}: {item.about}" for item in lessons.LESSONS), solved])

    def conferir_arquivo(self, arquivo: str) -> str:
        checks = self.services.security_service.file(self._shared_file(arquivo))
        return "\n".join(f"- {check.title}: {check.value}. {check.advice}".rstrip(" .") for check in checks)

    # The person and the conversations

    def mudar_perfil(self, nome: str = "", foto: str = "", tirar_foto: bool = False) -> str:
        if not (nome.strip() or foto.strip() or tirar_foto):
            raise ValidationError("Diga o novo nome ou a foto.")
        service = self.services.profile_service
        photo: Path | None = self._shared_file(foto) if foto.strip() else None
        if tirar_foto and not photo:
            service.remove_profile_photo()
        if nome.strip() or photo:
            service.update_profile(name=nome.strip() or None, photo_source=photo)
        return "Perfil mudado."

    def ver_conversas(self) -> str:
        service = self.services.agent_service
        projects = {item.id: item.name for item in service.list_projects()}
        lines = [f"Projetos: {'; '.join(projects.values()) or 'nenhum'}"]
        for item in service.list_threads()[:100]:
            lines.append(f"{item.id}. {item.title}" + (f" ({projects[item.project_id]})" if item.project_id in projects else "") + f", {format_moment(item.updated_at)}")
        return "\n".join(lines)

    def organizar_conversa(self, id: int, nome: str = "", projeto: str = "") -> str:  # noqa: A002
        service = self.services.agent_service
        thread = service.get_thread(int(id))
        if not (nome.strip() or projeto.strip()):
            raise ValidationError("Diga o novo nome ou o projeto.")
        if nome.strip():
            service.rename_thread(thread.id, nome)
        if projeto.strip():
            wanted = fold(projeto.strip())
            found = next((item for item in service.list_projects() if fold(item.name) == wanted), None)
            if wanted != "nenhum" or found:
                # Without a folder: which files a project opens is a choice of the person.
                found = found or service.save_project(None, projeto, "", "")
            service.move_thread(thread.id, found.id if found else None)
        return f"Conversa organizada: {service.get_thread(thread.id).title}"


def refreshed_rates(services) -> str:
    """Ask for the rates again, and say why when it does not work."""
    try:
        services.rates_service.update()
    except TaskfyError as exc:
        return str(exc)
    return ""
