"""Um Taskfy de PC só para testes, com dados inventados numa pasta temporária.

Recebe um comando JSON por linha e responde com uma linha JSON.
"""

import json
import os
import sys
import tempfile
import time
import wave
import zipfile
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cronograma_de_teste  # noqa: E402
import reposicao_de_teste  # noqa: E402

from taskfy.app.bootstrap import build_services  # noqa: E402
from taskfy.app.config import AppConfig  # noqa: E402
from taskfy.core.base_language import Problem, Scope, cached, shown, simple  # noqa: E402
from taskfy.core.bases import Base, Shelf, as_text, set_property  # noqa: E402
from taskfy.core.errors import NotFoundError, TaskfyError  # noqa: E402
from taskfy.core.notebook_text import split, split_note  # noqa: E402
from taskfy.core.quick_add import parse_quick_task  # noqa: E402
from taskfy.core.quick_entry import parse_entry  # noqa: E402
from taskfy.core.services import body_service, gym_report, gym_service  # noqa: E402
from taskfy.core.services.briefing_service import agenda_text, mail_text, weather_text  # noqa: E402
from taskfy.core.services.github_service import read_alerts, read_projects, read_tasks  # noqa: E402
from taskfy.core.services.money_service import goal_text, next_due, plan_text  # noqa: E402
from taskfy.core.services.rates_service import read as read_rate  # noqa: E402
from taskfy.core.services.worth_service import held_text  # noqa: E402
from taskfy.core.shelf import category_of, guess  # noqa: E402
from taskfy.core.statement import parse_cents, read_statement, typed_amount  # noqa: E402
from taskfy.core.text import fold  # noqa: E402
from taskfy.core.time_utils import local_now  # noqa: E402
from taskfy.core.vault import Note, Stamp  # noqa: E402
from taskfy.core.vault_text import parse, toggle_task  # noqa: E402
from taskfy.integrations.agents import events  # noqa: E402
from taskfy.integrations.forecast import read  # noqa: E402
from taskfy.integrations.google.calendar_service import period, read_event  # noqa: E402
from taskfy.integrations.google.gmail_service import Mail  # noqa: E402
from taskfy.integrations.google.text import plain  # noqa: E402
from taskfy.link import discovery  # noqa: E402

CELL = """A célula é a menor unidade da vida. As mitocôndrias produzem a energia que ela usa.

O núcleo guarda o material genético. A membrana escolhe o que entra e o que sai."""
CHAPTER = """<html xmlns="http://www.w3.org/1999/xhtml"><head><title>{0}</title></head>
<body><h1>{0}</h1>{1}<script>document.title='x'</script></body></html>"""


def _try(action, value):
    try:
        return action(value)
    except TaskfyError as error:
        return str(error)


def make_epub(path: Path) -> None:
    names = ["Partida", "O mar", "Chegada"]
    with zipfile.ZipFile(path, "w") as book:
        book.writestr("mimetype", "application/epub+zip")
        book.writestr(
            "META-INF/container.xml",
            '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
            '<rootfile full-path="OEBPS/livro.opf"/></rootfiles></container>',
        )
        items = "".join(
            f'<item id="c{i}" href="c{i}.xhtml" media-type="application/xhtml+xml"/>'
            for i in range(len(names))
        )
        refs = "".join(f'<itemref idref="c{i}"/>' for i in range(len(names)))
        book.writestr(
            "OEBPS/livro.opf",
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            "<dc:title>Viagem de teste</dc:title></metadata>"
            f"<manifest>{items}</manifest><spine>{refs}</spine></package>",
        )
        for index, name in enumerate(names):
            text = "<p>O barco saiu cedo e o vento ajudou durante toda a manhã.</p>" * 30
            book.writestr(f"OEBPS/c{index}.xhtml", CHAPTER.format(name, text))


def make_pdf(path: Path) -> None:
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        *[
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 420] /Contents "
            f"{content} 0 R /Resources << /Font << /F1 7 0 R >> >> >>"
            for content in (5, 6)
        ],
    ]
    for page in (1, 2):
        text = f"BT /F1 14 Tf 40 350 Td (Pagina {page} de teste sobre derivadas) Tj ET"
        objects.append(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream")
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    data, offsets = "%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{item}\nendobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    data += (
        f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n{table}trailer\n"
        f"<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF"
    )
    path.write_bytes(data.encode("latin-1"))


def make_song(path: Path, seconds: int, pitch: int) -> None:
    with wave.open(str(path), "wb") as song:
        song.setparams((1, 1, 8000, 0, "NONE", ""))
        song.writeframes(bytes(128 + (i // pitch % 2) * 8 for i in range(8000 * seconds)))


def fill(services, root: Path) -> None:
    now = local_now()
    categories = {c.name: c.id for c in services.category_service.list_categories()}
    first = next(iter(categories.values()), None)

    def task(title, days=None, hour=18, **values):
        if days is not None:
            due = (now + timedelta(days=days)).replace(hour=hour, minute=0, second=0, microsecond=0)
            values |= {"due_type": "datetime", "due_datetime": due.isoformat()}
        services.task_service.create_task({"title": title, "category_id": first, **values})

    task("Entregar o trabalho de história", days=-1)
    task("Estudar cálculo para a prova de sexta", days=0, hour=23, estimated_minutes=50)
    task("Pagar a conta de luz", days=1, recurrence_rule="mensal")
    task("Organizar as fotos da viagem")
    study = services.flashcard_service
    for name, cards in {
        "Inglês": [("although", "embora"), ("however", "porém"), ("thus", "assim"),
                   ("to achieve", "alcançar"), ("meanwhile", "enquanto isso")],
        "História": [("Ano da independência do Brasil", "1822"),
                     ("Ano da proclamação da República", "1889")],
    }.items():
        deck = study.create_deck(name)
        for front, back in cards:
            study.create_card(deck.id, front, back)
    notebooks = services.notebook_service
    biology = notebooks.create("Biologia")
    notebooks.add_text(biology.id, "Célula", CELL)
    notebooks.save_note(biology.id, "Lembrar", "Mitocôndria cai na prova.")
    folder = root / "Aulas"
    folder.mkdir()
    make_epub(folder / "Viagem de teste.epub")
    make_pdf(folder / "Apostila de cálculo.pdf")
    make_song(folder / "Trilha para estudar.wav", 20, 20)
    make_song(folder / "Chuva calma.wav", 15, 31)
    (folder / "Resumo.txt").write_text("Resumo da aula.\n", encoding="utf-8")
    services.link.share_folder(folder)
    services.link.scan_library()


class FakeAgent:
    """Um agente de mentira: pede para apagar um arquivo e responde. Nenhuma IA é chamada."""

    def __init__(self, emit, over=lambda: None, by=""):
        self.emit = emit
        self.over = over
        self.by = by

    def prompt(self, text: str) -> None:
        if text.startswith("Sem plano"):
            self.over()
            self.emit(events.TurnFinished(error="O limite do plano acabou.", unavailable=True))
            return
        self.emit(events.Started("sessao"))
        self.emit(events.ToolStarted("t1", "Ler: notas.txt", "file_path: notas.txt"))
        self.emit(events.ToolFinished("t1", True, "Comprar pão"))
        options = (events.Option("allow", "Permitir"), events.Option("always", "Permitir nesta conversa"), events.Option("deny", "Recusar", allow=False))
        self.emit(events.TextDelta("Vou apagar"))
        self.emit(events.PermissionAsked("p1", "Executar comando: rm notas.txt", "rm notas.txt", options))

    def answer(self, _request: str, option: str, _answers=None) -> None:
        done = "**Pronto**, apaguei `notas.txt`." if option in ("allow", "always") else "Tudo bem, não apaguei."
        text = f"{done}\n\n## O que sobrou\n\n1. Rever as tarefas\n2. Fechar o mês\n\n```\nls -la\n```"
        self.emit(events.TextBlock(text, self.by))
        self.emit(events.TurnFinished((events.Tokens("modelo", 900, 120),)))

    def stop(self) -> None:
        self.emit(events.TurnFinished(stopped=True))

    def __getattr__(self, _name):
        return lambda *_values: None


def start_control(services, app, root: Path) -> None:
    """O controle de mentira: nada aqui mexe no som nem na energia deste computador."""
    from PySide6.QtGui import QImage

    from taskfy.integrations.system import control, desktop
    from taskfy.ui import control_remote
    from taskfy.ui.audio_controller import AudioController

    state = {"volume": 60, "muted": False}
    app.done = []
    control.WINDOWS = True
    control.sound = lambda: dict(state)
    control.set_volume = lambda value: state.update(volume=value)
    control.set_muted = lambda muted: state.update(muted=muted)
    control.press_media_key = lambda name: app.done.append(name)
    control.programs = lambda: [{"id": f"app!{name}", "name": name} for name in ("Bloco de Notas", "Calculadora", "Spotify")]
    control.open_program = lambda app_id: app.done.append(app_id)
    control.power_actions = lambda: ["lock", "sleep", "restart", "shutdown"]
    control.do_power = lambda action: app.done.append(action)
    windows = {
        "1-1": ["Trabalho de história - Word", "WINWORD"], "2-1": ["YouTube - Google Chrome", "chrome"],
        "3-1": ["Sem título - Bloco de Notas", "notepad"], "4-1": ["Taskfy", "Taskfy"],
    }
    front, small = ["1-1"], {"3-1"}

    def act(action: str, key: str):
        app.done.append([action, key])
        if key not in windows:
            raise NotFoundError("Esta janela não está mais aberta.")
        if action == "focus":
            front[0] = key
            small.discard(key)
        elif action == "minimize":
            small.add(key)
        elif key == "1-1":
            return False  # O Word pergunta se quer salvar.
        else:
            del windows[key]

    desktop.list_windows = lambda: [
        {"id": key, "title": title, "program": program, "active": key == front[0] and key not in small,
         "minimized": key in small, "own": key == "4-1"}
        for key, (title, program) in windows.items()
    ]
    desktop.ACTIONS = {name: partial(act, name) for name in ("focus", "minimize", "close")}
    screen = QImage(1920, 1080, QImage.Format.Format_RGB32)
    screen.fill(0x2F6F8F)
    control_remote.grab_screen = lambda _index: (screen, 2)
    services.settings_service.set_bool(control_remote.ALLOWED, True)
    app.audio = AudioController(services)
    app.audio.set_volume(0)
    for name in ("Chuva calma", "Trilha para estudar"):
        make_song(root / f"{name}.wav", 20, 20)
    app.audio.enqueue([root / "Chuva calma.wav", root / "Trilha para estudar.wav"])
    app.control = control_remote.ControlDoor(services, app.audio)
    start_remote(services, app)
    start_leisure(services, app, root)


def start_live(services) -> None:
    """Discord, OBS e uma casa de mentira, já conectados."""
    from taskfy.integrations import discord
    from tests import fake_programs as fake

    fake.FakeDiscord(discord.PIPE)
    discord._ask_token = lambda _fields: {"access": "acesso-1", "refresh": "", "expires": time.time() + 9999}
    services.discord_service.connect(fake.CLIENT_ID)
    services.obs_service.connect(fake.FakeObs().port, fake.PASSWORD)
    services.home_service.connect(fake.FakeHome().address, fake.TOKEN)


def start_leisure(services, app, root: Path) -> None:
    """Steam, Wallpaper Engine e Spotify de mentira."""
    from PySide6.QtGui import QColor, QGuiApplication, QImage

    from taskfy.core.services import routine_service
    from taskfy.core.services.spotify_service import Item, Playing
    from taskfy.integrations.steam.library import Game
    from taskfy.integrations.wallpaper_engine import Wallpaper
    from taskfy.ui import leisure_remote
    from taskfy.ui.routine_remote import RoutineDoor

    def paint(name: str, width: int, height: int, hue: int) -> Path:
        image = QImage(width, height, QImage.Format.Format_RGB32)
        image.fill(QColor.fromHsv(hue, 150, 170))
        image.save(str(root / f"{name}.png"))
        return root / f"{name}.png"

    names = ("Corrida no Deserto", "Fazenda Tranquila", "Torre do Mago", "Xadrez", "Galáxia Perdida")
    games = [Game(n + 1, name, n < 3, 3 * 1024**3, 1766000000 if n < 2 else 0, 760 if n == 0 else 30 * n) for n, name in enumerate(names)]
    covers = {game.id: paint(f"jogo{game.id}", 600, 900, game.id * 50) for game in games[:4]}
    steam = services.steam_service
    steam.games = lambda: games
    steam.cover = covers.get
    for name in ("play", "install", "open_store"):
        setattr(steam, name, lambda number, name=name: app.done.append([name, number]))

    titles = ("Chuva na janela", "Aurora", "Cidade à noite", "Mar calmo", "Floresta")
    papers = [Wallpaper(f"w/{n}", title, "scene", root, paint(f"papel{n}", 512, 512, 40 + n * 60)) for n, title in enumerate(titles)]
    service, used, is_open = services.wallpaper_service, ["w/1"], [False]
    service.wallpapers = lambda: papers
    service.current = lambda _monitor=0: used[0]
    service.is_open = lambda: is_open[0]
    service.open_program = lambda: is_open.__setitem__(0, True)
    service.use = lambda key, _monitor=0: used.__setitem__(0, key)
    service.use_random = lambda _monitor=0: used.__setitem__(0, "w/4")
    service.command = lambda name: app.done.append(["papel", name])
    QGuiApplication.screens = staticmethod(lambda: [None, None])

    songs = [Item(f"spotify:track:{n}", f"Música {n}", "Banda Exemplo", "", f"https://open.spotify.com/track/{n}", 200_000) for n in range(1, 60)]
    now = {"item": songs[0], "playing": True, "position": 65_000, "device": "Computador", "device_id": "d1", "volume": 40, "shuffle": False, "repeat": "off"}
    liked = set()
    spotify = services.spotify_service
    leisure_remote.SPOTIFY_DELAY = 0

    def play(uris=None, *, context="", start=""):
        app.done.append(["spotify", context or len(uris or []), start])
        chosen = next((song for song in songs if song.uri == start), songs[0] if context or uris else now["item"])
        now.update(item=chosen, playing=True)

    spotify.connected = lambda: services.settings_service.get_bool("teste.spotify")
    spotify.playing = lambda: Playing(**now)
    spotify.is_liked = lambda uri: uri in liked
    spotify.set_liked = lambda uri, on: liked.add(uri) if on else liked.discard(uri)
    spotify.play = play
    spotify.pause = lambda: now.update(playing=False)
    spotify.next = lambda: now.update(item=songs[songs.index(now["item"]) + 1])
    spotify.previous = lambda: now.update(item=songs[max(0, songs.index(now["item"]) - 1)])
    spotify.seek = lambda ms: now.update(position=ms)
    spotify.set_volume = lambda value: now.update(volume=value)
    spotify.set_shuffle = lambda on: now.update(shuffle=on)
    spotify.move_to = lambda key: now.update(device_id=key, device="Celular" if key == "d2" else "Computador")
    spotify.add_to_queue = lambda uri: app.done.append(["fila", uri])
    spotify.devices = lambda: [("d1", "Computador"), ("d2", "Celular")]
    spotify.playlists = lambda: [Item("spotify:playlist:1", "Para treinar", "Ana"), Item("spotify:playlist:2", "Foco", "Ana")]
    spotify.tracks = lambda _playlist: songs
    spotify.search = lambda text: [song for song in songs if text.lower() in song.title.lower()][:10]
    spotify.recent = lambda: songs[:20]
    spotify.top = lambda _kind, _period: songs[20:40]
    app.leisure = leisure_remote.LeisureDoor(services)
    from taskfy.integrations import discord
    from taskfy.ui.live_remote import LiveDoor

    discord.PIPE = r"\\.\pipe\taskfy-celular-{}"  # Nunca o Discord de verdade.
    app.live = LiveDoor(services)
    routine_service.WALLPAPER_REST = 0
    app.routines = RoutineDoor(services)
    start_world(services)


def start_world(services) -> None:
    """Navios, satélites, tempo e aurora de mentira, sem pedir nada à internet."""
    import numpy as np

    from taskfy.core.world.model import Points, Snapshot, Weather
    from taskfy.core.world.sky import Orbits
    from taskfy.ui.world_remote import WorldAnswers

    now, world = time.time(), services.world_service
    ships = Points.build([
        {"name": f"Navio {n}", "lon": 18 + n % 9, "lat": 56 + n % 7, "speed": 6, "heading": n * 9, "when": now - 60,
         "size": 0.5, "kind": n % 4, "raw": {"id": n, "source": "Fintraffic", "type": 70, "destination": "HELSINKI"}}
        for n in range(60)
    ])
    station = [[25544], [now - 40000], [15.5 * 2 * np.pi / 86400], [0.0007], [0.9], [1.4], [2.8], [3.5], [0]]
    orbits = Orbits(["ISS (ZARYA)"], *(np.array(value) for value in station))
    latitude, longitude = np.mgrid[90:-91:-1, 0:360]
    wave = np.radians(longitude * 3)
    weather = Weather(
        35 - abs(latitude) * 0.8, np.maximum(0, np.sin(wave)) * 4, 50 + 50 * np.sin(wave),
        12 * np.cos(np.radians(latitude * 4)), 6 * np.sin(wave),
    )
    aurora = np.where(abs(latitude) > 62, 60, 0)
    data = {"ships": ships, "satellites": orbits, "aurora": aurora}
    world.load = lambda key: Snapshot(data[key], now - 60)
    world.weather = lambda hours=0: Snapshot(weather, now + hours * 3600)
    WorldAnswers(services)


def start_app():
    """Uma interface sem janela. A área de transferência dela é só dela, nunca a deste computador."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtWidgets import QApplication

    return QApplication([])


def start_phone(services, app) -> None:
    from taskfy.ui.phone_door import PhoneDoor

    app.phone, app.said = PhoneDoor(services), []

    def finish(title: str) -> None:
        services.task_service.complete_task(next(task.id for task in services.task_service.list_tasks() if task.title == title))

    app.finish = finish
    app.phone.said.connect(lambda text, address: app.said.append([text, address]))


class FakeHelper:
    """O acesso completo de mentira. Confere a assinatura do celular, como o verdadeiro, e só anota o que faria."""

    on = False

    def __init__(self):
        self.key, self.done = "", []

    def ask(self, question: dict) -> tuple[dict, bytes]:
        answer = {"full": "um desafio"}
        if question["do"] == "mao":
            answer |= {"done": True} if self._valid(question) else {"refused": True}
        return answer, b""

    def _valid(self, question: dict) -> bool:
        import base64

        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        point, sign = base64.b64decode(self.key), base64.b64decode(question["sign"])
        key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b"\4" + point)
        message = f"taskfy-acesso-1\num desafio\n{question['count']}\n{question['text']}".encode()
        pair = utils.encode_dss_signature(int.from_bytes(sign[:32], "big"), int.from_bytes(sign[32:], "big"))
        try:
            key.verify(pair, message, ec.ECDSA(hashes.SHA256()))
        except InvalidSignature:
            return False
        self.done += [event["do"] for event in json.loads(question["text"])["events"]]
        return True

    def close(self) -> None:
        pass


def start_remote(services, app) -> None:
    """A tela ao vivo de mentira: nada aqui vê a tela, mexe no mouse, digita nem ouve este computador."""
    import numpy as np
    from PySide6.QtGui import QGuiApplication

    from taskfy.integrations.system import full_access, hands, loopback, screen
    from taskfy.ui.screen_remote import KEYS, ScreenDoor

    down, across = np.mgrid[0:720, 0:1280]
    picture = np.stack([across // 6, down // 4, (across + down) // 8 + 40, across * 0 + 255], axis=2).astype(np.uint8)
    picture[200:520, 340:940] = 245
    picture[200:236, 340:940] = (120, 70, 40, 255)

    class Grabber:
        def __init__(self, monitor):
            self.monitor = monitor

        def grab(self):
            moving = picture[: self.monitor.height, : self.monitor.width].copy()
            place = int(time.monotonic() * 60) % 500
            moving[400:440, 360 + place : 400 + place] = (60, 160, 30, 255)
            return moving

        def close(self):
            pass

    class Listener:
        failed = False

        def after(self, seen, wait=1.0):
            time.sleep(0.05)
            return seen + 1, b"\1\0\2\0" * 1200

        def close(self):
            pass

    def send(items) -> int:
        for item in items:
            mouse, key = item.what.mouse, item.what.key
            if item.kind == 0:
                data = mouse.data if mouse.data < 2**31 else mouse.data - 2**32
                app.touched.append(["mouse", mouse.flags & 0x1FFF, data])
            elif key.flags & 4:
                app.touched.append(["letter", chr(key.scan), bool(key.flags & 2)])
            else:
                app.touched.append(["key", key.code, bool(key.flags & 2)])
        return len(items)

    app.touched = []
    screen.monitors = lambda: [screen.Monitor(0, 0, 1280, 720, True), screen.Monitor(1280, 0, 640, 480)]
    screen.cursor = lambda: (640, 180)
    screen.out_of_reach = screen.front_is_administrator = lambda: False
    screen.stay_awake = lambda: None
    screen.pointer = lambda: "arrow"
    screen.open_grabber, loopback.Listener, hands.send = Grabber, Listener, send
    hands._whole_desktop = lambda: (0, 0, 1920, 720)
    hands._swapped = lambda: False
    app.full = FakeHelper()
    full_access.state = lambda: full_access.State(app.full.on, True, True, app.remote._read(KEYS) if app.full.on else {})
    full_access._Pipe.open = lambda: app.full
    app.remote = ScreenDoor(services)
    app.remote.sign.tell = lambda _name, _controls, _listens=False: None
    app.remote.sign.show = lambda: None
    app.remote.asking.show = lambda: None
    app.shown = []
    app.remote.phone_showed.connect(lambda _device, _name, image: app.shown.append([image.width(), image.height()]))
    app.clipboard = QGuiApplication.clipboard


def remote_command(services, app, value) -> object:
    name, *values = value
    device = next((peer.device_id for peer in services.link.devices()), "")

    def work(_request) -> dict:
        if name == "allow":
            app.remote.allow(device, *values)
        elif name == "stop":
            app.remote.stop()
        elif name == "again":
            app.remote._closed_until.clear()
        elif name == "answer":
            app.remote._answer(*values)
        elif name == "fall":
            app.remote._end(app.remote.session, back=True)
        elif name == "stop_phone":
            app.remote.stop_phone(device)
        elif name == "copy":
            app.clipboard().setText(*values)
        elif name == "copied":
            return {"answer": app.clipboard().text()}
        return {}

    if name == "touched":
        touched, app.touched[:] = list(app.touched), []
        return touched
    if name == "full":
        from taskfy.link.signing import number_of
        from taskfy.ui.screen_remote import KEYS

        app.full.on, app.full.key = bool(values[0]), app.remote._read(KEYS).get(device, "")
        return number_of(app.full.key)
    if name == "full_done":
        done, app.full.done = app.full.done, []
        return done
    if name == "shown":
        shown, app.shown[:] = list(app.shown), []
        return shown
    if name == "asking":
        return app.remote._asked is not None
    if name == "open":
        return app.remote.session is not None
    return app.remote._in_interface(lambda: work(None)).get("answer")


def phone_command(app, value) -> object:
    from PySide6.QtGui import QGuiApplication, QImage

    door, (name, *values) = app.phone, value
    phone = next((peer.device_id for peer in door.devices()), "")
    if name == "turn":
        return door.turn(*values)
    if name == "finish":
        app.finish(*values)
        return door._in_interface(lambda: door.tasks_changed() or {})
    if name == "see":
        said, app.said = app.said, []
        return {"said": said, "allows": [part for part in ("clip", "ring") if door.phones.allows(phone, part)]}
    if name in ("copy", "paint"):

        def copy(_request) -> dict:
            if name == "copy":
                QGuiApplication.clipboard().setText(values[0])
            else:
                image = QImage(8, 8, QImage.Format.Format_RGB32)
                image.fill(0x336699)
                QGuiApplication.clipboard().setImage(image)
            return {}

        return door._here(copy)(None)
    if name == "copied":
        return door._here(lambda _request: {"text": QGuiApplication.clipboard().text(), "width": QGuiApplication.clipboard().image().width()})(None)
    return getattr(door.phones, name)(phone, *values)


def start_agent(services, app):
    """O agente vive na thread da interface, então o programa precisa de uma."""
    from taskfy.integrations.agents.plugins import Plugin
    from taskfy.integrations.agents.profiles import ClaudeProfiles
    from taskfy.integrations.agents.sessions import ClaudeSessions
    from taskfy.ui.agent_remote import ALLOWED, AgentDoor
    from taskfy.ui.agent_runner import AgentRunner

    service = services.agent_service
    ready = {"claude"}
    service.open_agent = lambda thread, emit: FakeAgent(emit, (lambda: ready.add("gemini")) if thread.engine == "claude" else lambda: ready.discard("gemini"),
                                                        "Torre · Qwen3.5 9B" if thread.engine == "local" else "")
    if "--com-modelo" in sys.argv:  # Dois computadores com o modelo gratuito, e o mais forte é o outro.
        from taskfy.core.services.model_places import HERE, Place

        ready.add("local")
        service.places._computers = lambda: {"f" * 32: "Torre"}
        service.places.look = lambda now=False: None
        service.places.places = lambda: [
            Place(HERE, "PC de teste", "Qwen3.5 2B", ready=True), Place("f" * 32, "Torre", "Qwen3.5 9B", "Placa Boa", 40, True),
        ]
    service._program = lambda key: "x" if key in ready else ""
    service.claude_in_reach = lambda: True
    service.settings.set(ALLOWED, "true")
    service.remember_offer("claude", (("default", "Padrão"),), (events.Command("revisar", "Revisa o código"),))
    service.profiles = ClaudeProfiles(service.folder / "claude" / "agents", service.folder / "removidos")
    service.sessions = ClaudeSessions(service.folder / "claude" / "projects")
    outside = service.sessions.folder / "C--site"
    outside.mkdir(parents=True)
    lines = [{"type": "user", "cwd": "", "message": {"content": "Corrija o menu do site"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "Corrigi."}]}}]
    (outside / "11111111-2222-3333-4444-555555555555.jsonl").write_text(
        "\n".join(json.dumps(line, separators=(",", ":")) for line in lines), encoding="utf-8"
    )
    (outside / "11111111-2222-3333-4444-555555555556.jsonl").write_text(
        '{"type":"user","cwd":"","message":{"content":"Revise os textos"}}\n'
        '{"type":"assistant","message":{"content":[{"type":"text","text":"Revisei."}]}}', encoding="utf-8"
    )
    soon = (datetime.now().astimezone() + timedelta(hours=2)).isoformat(timespec="seconds")
    service.keep_limits((events.Limit("five_hour", 91, soon, "warning"), events.Limit("seven_day", 12, soon)), everything=True)
    service.set_start_mode("auto")
    from taskfy.integrations.agents.servers import read_list

    servers = {item.name: item for item in read_list(
        "claude.ai Gmail: https://gmailmcp.example/mcp - ✔ Connected\ngithub: https://api.example/mcp (HTTP) - ! Needs authentication"
    )}
    service.servers.list = lambda: list(servers.values())
    service.servers.add_address = lambda name, address, header="": servers.update(
        {item.name: item for item in read_list(f"{name}: {address} - ✔ Connected")}
    )
    service.servers.remove = servers.pop
    service.save_project(None, "Site da escola", "", "Responda curto")
    found = {
        "a@loja": Plugin("a@loja", "notas", "loja", "Escreve notas", "1.0", installed=True, enabled=True),
        "b@loja": Plugin("b@loja", "fotos", "loja", "Edita fotos", source="https://example.com", installs=1200),
    }

    def change(action: str, plugin_id: str) -> None:
        values = {"install": {"installed": True, "enabled": True}, "uninstall": {"installed": False},
                  "enable": {"enabled": True}, "disable": {"enabled": False}}[action]
        found[plugin_id] = replace(found[plugin_id], **values)

    def install(plugin_id: str) -> None:
        time.sleep(0.3)
        if plugin_id == "c@loja":
            raise TaskfyError("O repositório não existe mais ou é privado.")
        change("install", plugin_id)

    found["c@loja"] = Plugin("c@loja", "sumido", "loja", "Não existe mais", installs=3)
    found["d@loja"] = Plugin("d@loja", "humanizer", "loja", "Reescreve textos", owned=True)
    found["e@synced"] = Plugin("e@synced", "humanizer", "synced", "Reescreve textos", "", installed=True, enabled=True, managed=True)
    service.plugins._change = lambda _action, plugin_id: install(plugin_id)
    service.plugins.list = lambda fresh=False: list(found.values())
    service.plugins.skills = lambda: []
    service.plugins.change = change
    app.runner = AgentRunner(service)
    app.door = AgentDoor(services, app.runner)


def note_map_numbers(count: int, pairs: list, wanted: list, points: list) -> list:
    import numpy as np

    from taskfy.ui.components.note_map import arrange, place_names, turned

    names = place_names([tuple(item) for item in wanted], np.array(points), {1: 3}, 16, (360, 500), {0})
    return [arrange(count, pairs, 40, globe=globe).tolist() for globe in (False, True)] + [turned(0.7, -0.3).tolist(), sorted([index, *place] for index, place in names.items())]


def expression_numbers(texts: list[str], note: str, formulas: dict[str, str], now: str) -> list:
    """O que cada expressão responde, ou o erro dela, e como o formulário a mostra."""
    made = Note("Projetos/App.md", Stamp(0, 0), note, fold(note), parse(note))
    entry, found = Shelf([made]).entries[made.path], []
    for text in texts:
        try:
            value = shown(Scope(entry, formulas, datetime.fromisoformat(now)).calculate(cached(text)))
        except Problem as exc:
            value = f"! {exc}"
        found.append([value, simple(text)])
    return found


def base_numbers(text: str, notes: dict[str, str], now: str, changes: list) -> list:
    """As tabelas de uma base, cada propriedade mudada, e como a base fica escrita."""
    shelf = Shelf([Note(path, Stamp(0, 0), body, fold(body), parse(body)) for path, body in notes.items()])
    base = Base(text)
    tables = [as_text(base.table(index, shelf, datetime.fromisoformat(now)), 50) for index in range(len(base.views))]
    changed = []
    for path, name, value in changes:
        try:
            changed.append(set_property(notes[path], name, value))
        except Problem as exc:
            changed.append(f"! {exc}")
    return [tables, [base.filter_form(index) for index in range(len(base.views))], shelf.names(), changed, base.text()]


def notes_command(services, root: Path, action: str, *values) -> object:
    agent = services.agent_service
    if not agent.vault():
        agent.use_vault(root / "notas", create=True)
    vault = agent.vault()
    if action == "write":
        return vault.write(*values, "substituir")
    if action == "read":
        return vault.exact(*values)
    if action == "remove":
        return vault.remove(*values)
    if action == "rename":
        return vault.rename(*values)
    if action == "search":
        return [[hit.path, hit.line, hit.heading] for hit in vault.search(*values)]
    if action == "backlinks":
        return [[hit.path, hit.line] for hit in vault.backlinks(*values)]
    if action == "parse":
        found = parse(*values)
        return [found.properties, [[item.level, item.text, item.line] for item in found.headings], found.links, found.tags]
    if action == "toggle":
        return toggle_task(*values)
    if action == "map":
        return note_map_numbers(*values)
    if action == "base":
        return base_numbers(*values)
    if action == "expressions":
        return expression_numbers(*values)
    if action == "note_source":
        name, path = values
        return services.notebook_service.add_note(services.notebook_service.create(name).id, path).title
    if action == "brief":
        return agent.memory.brief()
    if action == "remember":
        return agent.memory.remember(*values)
    return {path: vault.exact(path) for path in vault.files()}


def answer_accounts(services, value) -> object:
    """A conta e as conexões, com senhas inventadas. Veja testes/contas.test.js."""
    action, *values = value
    if action == "connect":
        for name, secret in values[0].items():
            services.settings_service.set_secret(name, secret)
        for name, text in values[1].items():
            services.settings_service.set(name, text)
        return None
    if action == "give":
        return [services.accounts.give_to(peer.device_id, values[0]) for peer in services.link.devices()]
    if action == "given":
        return [services.accounts.given_to(peer.device_id) for peer in services.link.devices()]
    if action == "profile":
        profile = services.profile_service.get_profile()
        return [profile.name, profile.photo, bool(profile.photo_path)]
    if action == "rename":
        return services.profile_service.update_profile(name=values[0]).name
    if action == "focus":
        for days, seconds in values:
            start = datetime.now().astimezone() - timedelta(days=days)
            record = services.focus_service.focus.create(None, None)
            services.focus_service.focus.update(record.id, {"state": "completed", "elapsed_seconds": seconds, "started_at": start.isoformat(), "ended_at": start.isoformat()})
        return None
    found = services.gamification_service.snapshot()
    return [found["level"], found["xp"], found["xp_into_level"], max(found["streaks"].values())]


def shelf_command(services, root: Path, action: str, *value) -> object:
    """The comics of the shelf: rules, a new one from a file, moving it, and where it is now."""
    shelf = services.book_service
    if action == "order":
        books = [SimpleNamespace(title=title, collection=collection) for title, collection in value]
        return [[name, [book.title for book in shelf.in_order(inside)]] for name, inside in shelf.collections(books).items() if name or inside]
    if action == "guess":
        return [guess(kind, *names) for kind, *names in value]
    if action == "add":
        name, data, collection = value
        path = root / name
        path.write_bytes(bytes.fromhex(data))
        shelf.import_many([(path, collection)])
        services.link.scan_library()
    if action == "move":
        shelf.place([book.id for book in shelf.list_books() if book.title == value[0]], category=value[1], collection=value[2])
        services.link.refresh_soon()
    return [[book.title, category_of(book), book.collection, book.progress_percent] for book in shelf.list_books()]


def start_extensions(services, value: str | None = None) -> str:
    """As extensões de mentira deste computador. Devolve o endereço do repositório delas.

    Com `value`, só libera o controle pelo celular, que também deixa adicionar e instalar.
    """
    from tests import fake_extensions as fake

    if value == "allow":
        services.settings_service.set_bool("control.remote", True)
        return fake.LINK

    extensions = services.reading_service.extensions
    extensions.engine = fake.FakeEngine()
    extensions.folder = lambda: services.config.data_dir / "leitor"
    extensions.folder().mkdir(exist_ok=True)
    repository, _name = services.reading_service.add_extension_store(fake.LINK)
    extensions.change(fake.PACKAGE, "install")
    services.link.refresh_soon()
    return repository.url


def main() -> None:
    discovery.own_addresses = lambda: ["127.0.0.1"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        services = build_services(AppConfig.for_testing(root / "pc"))
        link = services.link
        link._preferred_port, link._host, link._discovery_port = 0, "127.0.0.1", 0
        link.settings.set("link.name", "Computador")
        link.start()
        connections = [0]
        serve = link._server._server.process_request

        def counted(*args):
            connections[0] += 1
            serve(*args)

        link._server._server.process_request = counted
        if "--com-dados" in sys.argv:
            fill(services, root)

        def run(command: str, value) -> object:
            if command == "code":
                return {"text": link.invitation(link.open_code())}
            if command == "add":
                return services.task_service.create_task(value).id
            if command == "tasks":
                return [
                    [t.title, t.status, t.recurrence_rule]
                    for t in services.task_service.list_tasks()
                ]
            if command == "workout_days":
                return reposicao_de_teste.answer(services, value)
            if command == "schedule":
                return cronograma_de_teste.answer(services, value)
            if command == "devices":
                return [[peer.name, peer.kind] for peer in link.devices()]
            if command == "accounts":
                return answer_accounts(services, value)
            if command == "remove":
                return [link.remove_device(peer.device_id) for peer in link.devices()]
            if command == "scan":
                return link.scan_library()
            if command == "library":
                return [[i.title, [c.device_id for c in i.copies]] for i in link.library.items()]
            if command == "notebooks":
                book = services.notebook_service
                return [
                    [n.name, [s.title for s in book.sources(n.id)], [e.title for e in book.entries(n.id)]]
                    for n in book.list_notebooks()
                ]
            if command == "search":
                book = services.notebook_service
                notebook = next(n for n in book.list_notebooks() if n.name == value[0])
                return [c.text for c in book.ask(notebook.id, value[1], Event()).citations]
            if command == "notes":
                return notes_command(services, root, *value)
            if command == "course":
                folder = root / "materiais" / value[0]
                folder.mkdir(parents=True)
                for name in value[1:]:
                    (folder / name).write_bytes(name.encode() * 500)
                services.material_service.choose(folder.parent)
                link.scan_library()
                services.material_service.scan()
                return None
            if command == "study":
                materials = services.material_service
                return {
                    "materials": [[item.title, item.for_ai, item.seen_at is not None, item.stopped_at] for _name, items in materials.courses() for item in items],
                    "kept": [path.name for path in materials.kept_from_ai()[1:]],
                    "for_ai": [item.text for n in services.notebook_service.list_notebooks() for item in services.notebook_service.passages(n.id, for_ai=True)],
                    "homework": [[item.title, item.status] for item in services.homework_service.items()],
                }
            if command == "extensions":
                return start_extensions(services, value)
            if command == "shelf":
                return shelf_command(services, root, *value)
            if command == "split_note":
                return [[item.text, item.place] for item in split_note(value)]
            if command == "split":
                return [[item.text, item.place] for item in split(value, "p. 1")]
            if command == "phone":
                return phone_command(app, value)
            if command == "remote":
                return remote_command(services, app, value)
            if command == "controlled":
                return app.done
            if command == "control":
                return services.settings_service.set_bool("control.remote", value)
            if command == "spotify":
                return services.settings_service.set_bool("teste.spotify", value)
            if command == "live":
                return start_live(services)
            if command == "screen":
                return services.settings_service.set_bool("control.screen", value)
            if command == "addresses":
                discovery.own_addresses = lambda: value
                return None
            if command == "connections":
                return connections[0]
            if command == "knock":
                # A pessoa no computador: vê o número e responde.
                knock = services.link.door.waiting()
                if knock and value is not None:
                    services.link.answer_knock(knock.ticket, value)
                return knock and [knock.about["name"], knock.number]
            if command == "steps":
                if value:
                    services.security_service.set_learned(*value)
                return sorted(services.security_service.learned())
            if command == "online":
                return [
                    [book.title, services.reading_service.pages(book).page_index, book.progress_percent]
                    for book in services.book_service.list_books() if book.kind == "online"
                ]
            if command == "briefing":
                # As mesmas contas do celular, na mesma hora.
                now = datetime.fromisoformat(value).astimezone()
                return [[line.key, line.text] for line in services.briefing_service.lines(now=now)]
            if command == "weather_text":
                return [weather_text("Recife, Pernambuco", read(json.dumps(item).encode())) for item in value]
            if command == "google_text":
                now = datetime.fromisoformat(value["now"]).astimezone()
                found = [[event for item in day if (event := read_event(item))] for day in value["days"]]
                mails = [[Mail("", sender, subject, now, "") for sender, subject in some] for some in value["mails"]]
                return [[agenda_text(day, now) for day in found], [mail_text(some) for some in mails], [plain(text, 20) for text in value["plain"]]]
            if command == "google_period":
                begins, ends, whole = period(*value)
                return [begins.isoformat(timespec="seconds"), ends.isoformat(timespec="seconds"), whole]
            if command == "health":
                return list(services.tools_service.device_facts(link.devices()[0]))
            if command == "quick":
                now = datetime.fromisoformat(value["now"]).astimezone()
                found = parse_quick_task(value["text"], now=now)
                due = found.due.isoformat() if found.due else None
                return [found.title, due, found.recurrence_rule, found.estimated_minutes]
            if command == "github":
                found = [read_projects(value["projects"]), read_tasks(*value["tasks"]), read_alerts(value["alerts"])]
                return [[asdict(item) for item in part] for part in found]
            money = services.money_service
            if command == "statement":
                found = read_statement(value.encode("cp1252"))
                return [[[i.mark, i.day, i.title, i.cents, money.guess(i.title)] for i in found.lines], found.card, found.inverted]
            if command == "cents":
                return [_try(parse_cents, item) for item in value]
            if command == "typed":
                return [typed_amount(*item) for item in value]
            if command == "rates":
                return [_try(lambda item: read_rate(json.dumps(item[0]), date.fromisoformat(item[1])), item) for item in value]
            if command == "worth_add":
                return services.worth_service.add(*value)
            if command == "worth_move":
                [place] = [item.place.id for item in services.worth_service.held() if item.place.name == value[0]]
                return services.worth_service.save_move(place, *value[1:])
            if command == "goal_put":
                [goal] = [item.goal.id for item in money.goals() if item.goal.name == value[0]]
                return money.put_in_goal(goal, *value[1:])
            if command == "worth":
                found = services.worth_service.worth()
                return [
                    [[item.place.name, item.place.bank, item.cents, item.put, held_text(item)] for item in found.held],
                    [[item.name, item.cents] for item in found.loose], [found.kept, found.invested, found.goods, found.total],
                    found.kinds, found.banks, found.history, found.change,
                    [[item.day, item.cents, item.note] for goal in money.goals() for item in money.savings(goal.goal.id)],
                ]
            if command == "next_due":
                return [next_due(*item) for item in value]
            lock = services.money_lock
            if command == "lock":
                return _try(lambda item: getattr(lock, item[0])(*item[1:]), value)
            if command == "money_typed":
                return [_try(lambda item: list(parse_entry(item[0], date.fromisoformat(item[1]))), item) for item in value]
            if command == "money_plan":
                texts = [[money.compared(month), money.history(month)] for month in value]
                return [plan_text(money.plan()), money.limit_warnings(), texts, [goal_text(item) for item in money.goals()]]
            if command == "money_import":
                money.import_lines(read_statement(value.encode()).lines)
                return None
            if command == "money_bill":
                return money.save_bill(*value)
            if command == "money_pay":
                [bill] = money.bills()
                return money.pay_bill(bill.id, 0, value)
            if command == "money":
                return [
                    sorted([item.title, item.cents, item.day, item.category] for item in money.entries()),
                    [[bill.title, bill.due, bill.times] for bill in money.bills()],
                    [[item.goal.name, item.cents] for item in money.goals()],
                ]
            gym = services.gym_service
            if command == "voice":
                from taskfy.integrations.speech.tone import Tone

                if value:
                    services.voice_service.set_tone(Tone(*value))
                tone = services.voice_service.tone()
                return [tone.speed, tone.pitch, tone.robot]
            if command == "gym_fill":
                bench = gym.save_exercise("Supino reto", "Peito")
                workout = gym.save_workout("Treino A", [1, 4])
                gym.add_item(workout, bench, 4, 8)
                gym.log(bench, 10, 40, workout)
                return ["Supino reto", "Treino A"]
            if command == "gym":
                return [
                    [[w.name, [exercise.name for _item, exercise in gym.items(w.id)]] for w in gym.workouts()],
                    sorted([item.weight, item.reps] for item in gym.gym.sets()),
                ]
            if command == "gym_plans":
                return [
                    [w.name, w.about, w.cardio, w.cardio_max, w.minutes, w.minutes_max, w.calories, w.calories_max,
                     [[exercise.name, exercise.muscle, exercise.rest_seconds, exercise.notes, item.reps, item.reps_max] for item, exercise in gym.items(w.id)]]
                    for w in gym.workouts()
                ]  # fmt: skip
            if command == "gym_options":
                if value:  # The workout, the planned exercise and the names of the options.
                    workout, main, names = value
                    known = {item.name: item.id for item in gym.exercises()}
                    chosen = next(item for item in gym.workouts() if item.name == workout)
                    gym.set_options(next(item.id for item, one in gym.items(chosen.id) if one.name == main), [known[name] for name in names])
                return [[w.name, sorted([gym.exercise(key).name, [one.name for one in found]] for key, found in gym.options(w.id).items())] for w in gym.workouts()]
            if command == "gym_drawings":
                return sorted(
                    [item.name, item.drawing, item.rest_seconds, item.rest_max, getattr(gym_service.drawing_of(item), "key", None)]
                    for item in gym.exercises()
                )
            if command == "gym_names":
                return [getattr(gym_service.drawing_by_name(name), "key", None) for name in value]
            if command == "gym_end":
                step, offset = value
                end = services.workout_end
                if step != "see":
                    end.finish() if step == "finish" else end.reopen()
                found = end.training(gym_service.local_today() + timedelta(days=offset))
                return found and [found.title, found.said, found.finished, found.sets, found.minutes, round(found.volume, 3), found.lines()]
            if command == "body_report":
                body, days = services.body_service, [date.fromisoformat(day) for day in value]
                return {
                    "parts": [[title, [[size.key, size.title, size.unit, size.least, size.most] for size in sizes]] for title, sizes in body_service.PARTS],
                    "reports": [[services.gym_report.report(kind, day).lines() for kind, _title in gym_report.KINDS] for day in days],
                    "bars": [[list(map(list, services.gym_report.report(kind, day).bars)) for kind, _title in gym_report.KINDS] for day in days],
                    "sheets": [body.day_lines(day) for day in days],
                    "latest": body.latest_lines(),
                    "days": [day.isoformat() for day in body.days()],
                }
            if command == "body_save":
                day, values, note = value
                return services.body_service.save(values, date.fromisoformat(day), note)
            if command == "gym_counts":
                for name, counts, earlier in value:
                    gym.set_counts(next(item.id for item in gym.exercises() if item.name == name), counts, earlier)
                return None
            if command == "gym_weights":
                bests = gym.bests()
                plans = {item.exercise_id: item for w in gym.workouts() for item, _exercise in gym.items(w.id)}
                return sorted(
                    [
                        item.name, item.counts, gym_service.counts_by_name(item.name), list(gym.guess(item.id, 10)),
                        gym.suggestion(plans[item.id]) if item.id in plans else None,
                        [[best.value, best.counted] for best in bests.get(item.id, [])],
                        [[day.best, round(day.volume, 3), round(day.estimate, 3), gym_service.sets_text(item.kind, day.sets)] for day in gym.history(item.id)],
                        sorted([load.weight, load.counts] for load in gym.gym.loads(item.id)),
                    ]
                    for item in gym.exercises()
                ), sorted([item.title, item.detail] for item in services.achievement_service.earned("gym"))  # fmt: skip
            if command == "gym_drops":
                return [[list(gym_service.next_drop(*item)), gym_service._drops("weight", item[3], item[0], [(max(0, item[0] - 1.25), 3)]) if item[3] != "assist" and item[0] else ""] for item in value]
            if command == "gym_more":
                return [
                    sorted([item.day, item.weight] for item in gym.gym.loads()),
                    [len(photo) for photo in gym.photos().values()],
                    {key: [value for _day, value in days] for key, days in services.body_service.history().items()},
                    sorted(item.title for item in services.achievement_service.earned("gym")),
                    [[item.title, item.progress_text] for item in services.achievement_service.waiting("gym")],
                ]
            raise ValueError(command)

        def listen() -> None:
            print(json.dumps({"port": link.port}), flush=True)
            for line in sys.stdin:
                request = json.loads(line)
                try:
                    answer = {"ok": run(request["command"], request.get("value"))}
                except Exception as error:  # noqa: BLE001 - goes to the test
                    answer = {"error": repr(error)}
                print(json.dumps(answer), flush=True)

        if "--com-agente" in sys.argv or "--com-celular" in sys.argv:
            app = start_app()
            from PySide6.QtCore import QMetaObject, Qt

            start_phone(services, app)
            if "--com-agente" in sys.argv:
                start_agent(services, app)
                start_control(services, app, root)

            def listen_and_quit() -> None:
                listen()
                # Com janelas, o programa só fecha se o pedido chegar pela thread da interface.
                QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

            Thread(target=listen_and_quit, daemon=True).start()
            app.exec()
        else:
            listen()
        link.stop()


main()
