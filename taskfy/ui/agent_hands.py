"""What an agent does in the open Taskfy: music, sound, programs, windows, games, focus, screens and power.

Spotify stays out: its rules do not let an AI agent control it. Only the local music is here.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.time_utils import format_moment
from taskfy.integrations.agents.bridge import Bridge
from taskfy.integrations.agents.tools_house import IN_WINDOW as HOUSE
from taskfy.integrations.agents.tools_server import (
    ADJUSTMENTS,
    POWER_ACTIONS,
    SCREENS,
    VALUES,
    WALLPAPER_ACTIONS,
)
from taskfy.integrations.system import control, desktop
from taskfy.ui.agent_house import HouseHands
from taskfy.ui.agent_screen import ScreenHands
from taskfy.ui.audio_controller import track_title
from taskfy.ui.door import Door, number
from taskfy.ui.pages.settings_page import ACCENTS, THEMES

SHOWN = 60


def matches(text: str, name: str) -> bool:
    return all(word in name.casefold() for word in text.casefold().split())


def pick(text: str, items: list, name: Callable, what: str):
    """The only item meant by the text. In doubt nothing is done, and the agent says the names."""
    listed = [item for item in items if text.strip() and matches(text, name(item))]
    exact = [item for item in listed if name(item).casefold() == text.strip().casefold()]
    found = exact or listed
    if not found:
        raise NotFoundError(f"{what} “{text}”: nada encontrado.")
    if len({name(item).casefold() for item in found}) > 1:  # With the very same name, the first one, the front window.
        names = "; ".join(name(item) for item in found[:15])
        raise ValidationError(f"{what} “{text}”: há mais de um. {names}. Diga o nome completo.")
    return found[0]


def window_name(item: dict) -> str:
    return f"{item['title']} ({item['program']})" if item["program"] else item["title"]


class AgentHands(HouseHands, ScreenHands, Door):
    """The names of the methods are the names of the tools in `tools_server`."""

    ACTIONS = (
        "listar_musicas", "tocar_musica", "controlar_musica", "ajustar_som", "listar_programas", "abrir_programa",
        "listar_janelas", "mostrar_janela", "fechar_janela", "listar_jogos", "abrir_jogo", "listar_papeis_de_parede",
        "trocar_papel_de_parede", "foco", "abrir_tela", "energia", "listar_aparelhos", "baixar_arquivo", "abrir_arquivo",
        "abrir_site", "abrir_livro", "usar_material", "assistir_anime", "mudar_aparencia", "mudar_ajuste", "listar_rotinas", "usar_rotina",
        "tocar_celular", "copiar_para_o_celular", "ver_tela", "usar_mouse", "usar_teclado", *HOUSE,
    )  # fmt: skip
    # These touch no widget, and reading the Start menu or the games would hold the window.
    SLOW = (
        "listar_programas", "abrir_programa", "listar_janelas", "mostrar_janela", "fechar_janela", "listar_jogos",
        "abrir_jogo", "listar_papeis_de_parede", "trocar_papel_de_parede", "listar_aparelhos", "baixar_arquivo",
        "listar_rotinas", "usar_rotina", "ver_tela", "usar_mouse", "usar_teclado", *(name for name in HOUSE if name != "mudar_fila"),
    )  # fmt: skip

    def __init__(self, window):
        super().__init__(window.services.settings_service, window)
        self.window = window
        self.audio = window.audio_controller
        self.focus = window.services.focus_service
        self._bridge: Bridge | None = None
        self._start_screen()

    def env(self) -> dict[str, str]:
        """What the tools need to find this window. The pipe opens with the first conversation."""
        if not self._bridge:
            self._bridge = Bridge(self.act)
        return self._bridge.env()

    def close(self) -> None:
        self.sign.hide()
        if self._bridge:
            self._bridge.close()
            self._bridge = None

    def act(self, action: str, fields: dict) -> str:
        if action not in self.ACTIONS:
            raise ValidationError(f"O Taskfy não conhece a ação {action}.")
        work: Callable[..., str] = getattr(self, action)
        try:
            inspect.signature(work).bind(**fields)
        except TypeError:
            raise ValidationError(f"Campos errados para {action}: {', '.join(fields) or 'nenhum'}.") from None
        return work(**fields) if action in self.SLOW else self._in_interface(lambda: work(**fields))

    # Music and sound

    def _tracks(self, text: str) -> list[tuple[int, str]]:
        names = enumerate(map(track_title, self.audio.playlist))
        return [(index, name) for index, name in names if matches(text, name)]

    def listar_musicas(self, busca: str = "") -> str:
        found = self._tracks(busca)
        if not found:
            return "Nenhuma música encontrada na fila do Taskfy."
        more = f"\n(e mais {len(found) - SHOWN})" if len(found) > SHOWN else ""
        return "\n".join(f"{index + 1}. {name}" for index, name in found[:SHOWN]) + more

    def tocar_musica(self, busca: str = "") -> str:
        self._require_player()
        if busca:
            found = self._tracks(busca)
            if not found:
                raise NotFoundError(f"Nenhuma música da fila tem “{busca}” no nome.")
            self.audio.play_index(found[0][0])
        elif not self.audio.is_playing():
            self.audio.toggle_playback()
        return f"Tocando: {track_title(self.audio.current_track())}"

    def controlar_musica(self, acao: str, volume: int | None = None, ligado: bool = True) -> str:
        ways = {"aleatorio": "audio.shuffle", "repetir_lista": "audio.loop_playlist", "repetir_musica": "audio.loop_current"}
        if acao in ways:
            self.window.services.settings_service.set_bool(ways[acao], bool(ligado))
            if page := self.window.pages.open("music"):
                page.refresh()
            return f"{acao.replace('_', ' ').capitalize()}: {'ligado' if ligado else 'desligado'}."
        self._require_player()
        if acao == "pausar":
            self.audio.pause()
            return "Música pausada."
        if acao == "volume":
            self.audio.set_volume(self._percent(volume))
            return f"Volume da música em {self.audio.volume()}%."
        step = {"proxima": self.audio.next_track, "anterior": self.audio.previous_track}.get(acao)
        if not step:
            raise ValidationError(f"Use pausar, proxima, anterior, volume, {', '.join(ways)}.")
        step()
        return f"Agora: {track_title(self.audio.current_track())}"

    def _require_player(self) -> None:
        if not self.audio.available():
            raise ValidationError("O player não está disponível nesta instalação.")
        if not self.audio.playlist:
            raise ValidationError("A fila de músicas está vazia. Adicione músicas na aba Música.")

    @staticmethod
    def _percent(value: object) -> int:
        percent = number(value, "volume")
        if not 0 <= percent <= 100:
            raise ValidationError("O volume vai de 0 a 100.")
        return percent

    def ajustar_som(self, volume: int | None = None, mudo: bool | None = None) -> str:
        if volume is None and mudo is None:
            raise ValidationError("Informe o volume ou se o som fica mudo.")
        if control.sound() is None:
            raise ValidationError("O som deste computador não pode ser controlado.")
        if volume is not None:
            control.set_volume(self._percent(volume))
        if mudo is not None:
            control.set_muted(bool(mudo))
        now = control.sound() or {}
        return f"Som do computador em {now.get('volume', volume)}%" + (", mudo." if now.get("muted") else ".")

    # Programs

    def listar_programas(self, busca: str = "") -> str:
        found = [item["name"] for item in control.programs() if matches(busca, item["name"])]
        return "\n".join(found[:300]) or "Nenhum programa encontrado."

    def abrir_programa(self, nome: str) -> str:
        """Only what is in the Start menu: an agent never sends a path or a command here."""
        found = pick(nome, control.programs(), lambda item: item["name"], "Programa")
        control.open_program(found["id"])
        return f"Abrindo {found['name']}."

    def listar_rotinas(self) -> str:
        found = self.window.services.routine_service.routines()
        return "\n".join(f"{item.name}: {item.summary()}" for item in found) or "Nenhuma rotina criada."

    def routine_is_quiet(self, name: str) -> bool:
        """Called from any thread, before the agent uses a routine."""
        try:
            return pick(name, self.window.services.routine_service.routines(), lambda item: item.name, "Rotina").is_quiet()
        except TaskfyError:
            return True  # There is no such routine, and nothing will run.

    def usar_rotina(self, nome: str) -> str:
        service = self.window.services.routine_service
        found = pick(nome, service.routines(), lambda item: item.name, "Rotina")
        problems = service.run(found.id, len(QGuiApplication.screens()))
        return f"{found.name}: " + ("tudo pronto." if not problems else "isto não funcionou: " + "; ".join(problems))

    # Windows

    def listar_janelas(self) -> str:
        return "\n".join(map(window_name, desktop.list_windows())) or "Nenhuma janela aberta."

    def mostrar_janela(self, nome: str, minimizar: bool = False) -> str:
        found = pick(nome, desktop.list_windows(), window_name, "Janela")
        desktop.ACTIONS["minimize" if minimizar else "focus"](found["id"])
        return f"Janela {'minimizada' if minimizar else 'na frente'}: {window_name(found)}"

    def fechar_janela(self, nome: str) -> str:
        found = pick(nome, desktop.list_windows(), window_name, "Janela")
        if desktop.ACTIONS["close"](found["id"]) is not False:
            return f"Janela fechada: {window_name(found)}"
        return f"A janela continua aberta e talvez esteja perguntando se deve salvar: {window_name(found)}"

    # Steam and Wallpaper Engine

    def listar_jogos(self, busca: str = "") -> str:
        steam = self.window.services.steam_service
        hidden = steam.hidden()
        found = [game for game in steam.games() if game.id not in hidden and matches(busca, game.name)]
        lines = [f"{game.name}: {'instalado' if game.installed else 'não instalado'}" for game in found[:200]]
        return "\n".join(lines) or "Nenhum jogo encontrado."

    def abrir_jogo(self, nome: str) -> str:
        steam = self.window.services.steam_service
        found = pick(nome, [game for game in steam.games() if game.installed], lambda game: game.name, "Jogo instalado")
        steam.play(found.id)
        return f"Pedi à Steam para abrir {found.name}."

    def listar_papeis_de_parede(self, busca: str = "") -> str:
        found = [item.title for item in self.window.services.wallpaper_service.wallpapers() if matches(busca, item.title)]
        return "\n".join(found[:200]) or "Nenhum papel de parede encontrado."

    def trocar_papel_de_parede(self, nome: str = "", acao: str = "", monitor: int = 1) -> str:
        service = self.window.services.wallpaper_service
        if acao:
            if acao not in WALLPAPER_ACTIONS:
                raise ValidationError(f"Ações: {', '.join(WALLPAPER_ACTIONS)}.")
            service.command(WALLPAPER_ACTIONS[acao])
            return f"Papel de parede: {acao.replace('_', ' ')}."
        where = number(monitor, "monitor") - 1
        if not 0 <= where < len(QGuiApplication.screens()):
            raise ValidationError(f"Este computador tem {len(QGuiApplication.screens())} monitor(es).")
        if not nome.strip():
            return f"Papel de parede sorteado: {service.use_random(where).title}"
        found = pick(nome, service.wallpapers(), lambda item: item.title, "Papel de parede")
        service.use(found.id, where)
        return f"Papel de parede trocado: {found.title}"

    # Taskfy itself

    def foco(self, acao: str, minutos: int | None = None, tarefa: int | None = None) -> str:
        active = self.focus.active_session()
        if acao == "ver":
            return self._focus_seen(active)
        if acao == "iniciar":
            minutes = number(minutos, "minutos") if minutos is not None else None
            if minutes is not None and not 1 <= minutes <= 600:
                raise ValidationError("O foco vai de 1 a 600 minutos.")
            self.focus.start(number(tarefa, "tarefa") if tarefa is not None else None, minutes)
            self.window.show_page("focus")
            return "Foco iniciado" + (f" por {minutes} minutos." if minutes else ".")
        change = {"pausar": self.focus.pause, "continuar": self.focus.resume, "parar": self.focus.stop}.get(acao)
        if not change:
            raise ValidationError("Use iniciar, pausar, continuar, parar ou ver.")
        if not active:
            raise ValidationError("Não há foco em andamento.")
        change(active.id)
        if page := self.window.pages.open("focus"):
            page.refresh()
        return {"pausar": "Foco pausado.", "continuar": "Foco retomado.", "parar": "Foco encerrado."}[acao]

    def _focus_seen(self, active) -> str:
        tasks = self.window.services.task_service

        def title(session) -> str:
            try:
                return tasks.get(session.task_id).title if session.task_id else "sem tarefa"
            except TaskfyError:
                return "sem tarefa"

        now = f"Em andamento há {self.focus.elapsed_seconds(active) // 60} min, {title(active)}." if active else "Nenhum foco em andamento."
        past = [item for item in self.focus.list_recent(20) if not active or item.id != active.id]
        return "\n".join([now, *(f"- {format_moment(item.started_at)}, {self.focus.elapsed_seconds(item) // 60} min: {title(item)}" for item in past)])

    def abrir_tela(self, tela: str) -> str:
        if tela not in SCREENS:
            raise ValidationError(f"Telas: {', '.join(SCREENS)}.")
        self.window.show_page(SCREENS[tela])
        self.window.open_from_tray()
        return "Tela aberta no Taskfy."

    # Files, sites and devices

    def listar_aparelhos(self) -> str:
        link = self.window.services.link
        lines = [f"{peer.name}: {'ligado' if link.online(peer.device_id) else 'desligado'}" for peer in link.devices()]
        return "\n".join([f"{link.name}: este computador", *lines])

    def tocar_celular(self, parar: bool = False) -> str:
        door = self.window.phone_door
        phones = door.devices()
        if not phones:
            raise NotFoundError("Nenhum celular está conectado ao Taskfy.")
        near = [peer for peer in phones if door.link.online(peer.device_id)] or phones
        for peer in near:
            door.ring(peer.device_id, not parar)
        return "O celular vai parar de tocar." if parar else "O celular vai tocar por até 1 minuto."

    def copiar_para_o_celular(self, texto: str) -> str:
        self.window.phone_door.send_text(texto)
        return "Texto enviado ao celular."

    def _file(self, name: str):
        services = self.window.services
        items = services.material_service.open_to_ai(services.link.library.items(search=name))
        return pick(name, items, lambda item: item.name, "Arquivo")

    def usar_material(self, id: int, caderno: str) -> str:  # noqa: A002
        services = self.window.services
        item = services.material_service.get(int(id))
        if not item.for_ai:
            raise NotFoundError("Este material não está na lista. Veja ver_materiais.")
        notebook = pick(caderno, services.notebook_service.list_notebooks(), lambda known: known.name, "Caderno")
        services.material_service.use(item, notebook.id)
        return f"“{item.title}” está sendo lido para o Caderno {notebook.name}. O andamento aparece em Cadernos, Materiais."

    def baixar_arquivo(self, nome: str) -> str:
        link = self.window.services.link
        item = self._file(nome)
        if item.copy_on(link.device_id):
            return f"{item.name} já está neste computador."
        return f"Arquivo baixado: {link.download(item.sha256)}"

    def abrir_arquivo(self, nome: str) -> str:
        item = self._file(nome)
        if item.kind == "other":
            raise ValidationError("O agente só abre livros, músicas, vídeos, imagens e documentos.")
        copy = item.copy_on(self.window.services.link.device_id)
        if not copy or not Path(copy.path).is_file():
            raise NotFoundError(f"{item.name} não está neste computador. Use baixar_arquivo antes.")
        QDesktopServices.openUrl(QUrl.fromLocalFile(copy.path))
        return f"Abrindo {item.name}."

    def abrir_site(self, endereco: str) -> str:
        url = QUrl(endereco.strip(), QUrl.ParsingMode.StrictMode)
        if not url.isValid() or url.scheme() != "https" or not url.host() or url.userInfo():
            raise ValidationError("O endereço precisa começar com https:// e não pode ter senha.")
        QDesktopServices.openUrl(url)
        return f"Abrindo {url.host()} no navegador."

    # Shelf, anime and appearance

    def abrir_livro(self, id: int) -> str:  # noqa: A002
        book = self.window.services.book_service.get(number(id, "id"))
        self.abrir_tela("estante")
        self.window.pages["bookshelf"].open_book(book.id)
        return f"Abrindo {book.title}."

    def assistir_anime(self, anime: int, episodio: int | None = None) -> str:
        service = self.window.services.anime_service
        series = service.get(number(anime, "anime"))
        if episodio is None:
            found = service.next_episode(series.id)
        else:
            wanted = number(episodio, "episódio")
            found = next((item for item in service.episodes(series.id) if item.number == wanted), None)
        if not found:
            raise NotFoundError("Não há episódio para tocar.")
        self.abrir_tela("anime")
        page = self.window.pages["anime"]
        page.open_series(series.id)
        page.play(found.id)
        return f"Tocando {series.title}, episódio {found.number}."

    def mudar_aparencia(self, tema: str = "", cor: str = "") -> str:
        if not tema.strip() and not cor.strip():
            return f"Temas: {'; '.join(name for name, _key in THEMES)}\nCores: {'; '.join(name for name, _key in ACCENTS)}"
        theme = pick(tema, THEMES, lambda item: item[0], "Tema") if tema.strip() else None
        accent = pick(cor, ACCENTS, lambda item: item[0], "Cor") if cor.strip() else None
        if theme:
            self.window.services.profile_service.update_profile(theme_preference=theme[1])
        # Each theme has its own accent, so one chosen for the previous theme is dropped.
        self.window.services.settings_service.set("ui.accent", accent[1] if accent else "")
        self.window.apply_theme()
        return "Aparência: " + ", ".join(item[0] for item in (theme, accent) if item)

    def mudar_ajuste(self, ajuste: str, ligado: bool | None = None, valor: str = "") -> str:
        if ajuste in VALUES:
            return self._set_value(ajuste, str(valor).strip())
        if ajuste not in ADJUSTMENTS or not isinstance(ligado, bool):
            raise ValidationError(f"Ajustes: {', '.join((*ADJUSTMENTS, *VALUES))}, com ligado ou valor. Os outros só o usuário muda, em Configurações.")
        self.window.services.settings_service.set_bool(ADJUSTMENTS[ajuste], ligado)
        self._globe_follows(ADJUSTMENTS[ajuste])
        self.window._page_changed()
        return f"{ajuste.replace('_', ' ').capitalize()}: {'ligado' if ligado else 'desligado'}."

    def energia(self, acao: str) -> str:
        if acao == "cancelar":
            self.window.control_door.cancel()
            return "Desligamento cancelado."
        if acao not in POWER_ACTIONS:
            raise ValidationError("Use bloquear, suspender, reiniciar, desligar ou cancelar.")
        return self.window.control_door.agent_power(POWER_ACTIONS[acao])
