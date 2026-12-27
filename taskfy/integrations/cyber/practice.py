"""A small site with flaws on purpose, to practise attacks without Docker.

Only this computer reaches it. Nothing in it is real: the database lives in memory, is made again for each
request and only accepts reading. Each flaw has a corrected version, chosen on the page itself.
"""

from __future__ import annotations

import re
import sqlite3
from html import escape
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from urllib.parse import parse_qs, urlsplit

from taskfy.core.cyber.lessons import CHALLENGES
from taskfy.core.errors import ValidationError

PORT = 3100
ROLE, FIXED = "treino_papel", "treino_corrigido"
ORDERS = {
    1: ("dona", "Reserva da festa surpresa do Beto. Não contar!"),
    2: ("beto", "Pão na chapa e café"),
    3: ("ana", "Suco de laranja e misto quente"),
}
MOST_STEPS = 200  # Of 10 thousand instructions of the database. No exercise comes near it.
READING = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ}
SCRIPT = re.compile(r"<\s*script|<[^>]+\son\w+\s*=|javascript:", re.IGNORECASE)
STYLE = """body{font:17px/1.5 system-ui;max-width:760px;margin:0 auto;padding:24px;background:#fffaf2;color:#2b2118}
nav a{margin-right:16px}a{color:#8a3b12}input,button{font:inherit;padding:8px 10px;margin:4px 0}
pre{background:#2b2118;color:#fffaf2;padding:14px;overflow:auto;white-space:pre-wrap}
.win{background:#d9f2dc;padding:12px 16px;border-left:5px solid #22703a}li{margin:10px 0}"""


def _database() -> sqlite3.Connection:
    database = sqlite3.connect(":memory:")
    database.executescript(
        "CREATE TABLE usuarios (nome TEXT, senha TEXT);"
        "INSERT INTO usuarios VALUES ('dona', 'k9!vT2-lousa-Rio'), ('ana', 'suco123');"
    )
    # An injection may read this pretend table and nothing else: no files, no changes.
    database.set_authorizer(lambda action, *_: sqlite3.SQLITE_OK if action in READING else sqlite3.SQLITE_DENY)
    # Neither may it keep the processor busy or fill the memory.
    steps = iter(range(MOST_STEPS))
    database.set_progress_handler(lambda: int(next(steps, None) is None), 10_000)
    database.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
    database.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 20_000)
    return database


def login(name: str, password: str, fixed: bool) -> tuple[str, str]:
    """Who entered, and the command that was run or its error."""
    database = _database()
    try:
        if fixed:
            command = "SELECT nome FROM usuarios WHERE nome = ? AND senha = ?"
            found = database.execute(command, (name, password)).fetchone()
        else:
            command = f"SELECT nome FROM usuarios WHERE nome = '{name}' AND senha = '{password}'"
            found = database.execute(command).fetchone()
        return (str(found[0]) if found else ""), command
    except (sqlite3.Error, sqlite3.Warning, ValueError) as error:
        return "", f"{command}\n\nErro do banco: {error}"
    finally:
        database.close()


def query_problem(command: str) -> str:
    """What is still wrong with a login command written by the person, or nothing when it is safe."""
    def who(name: str, password: str) -> str:
        filled = command.replace("{nome}", name).replace("{senha}", password)
        database = _database()
        try:
            found = database.execute(filled, (name, password) if "?" in command else ()).fetchone()
            return str(found[0]) if found else ""
        finally:
            database.close()

    try:
        if who("ana", "suco123") != "ana":
            return "A Ana digitou a senha certa e não entrou. Confira a ordem: nome e depois senha."
        if who("ana", "errada"):
            return "A Ana entrou com a senha errada. O comando precisa conferir a senha."
    except (sqlite3.Error, sqlite3.Warning, ValueError) as error:
        return f"O banco não entendeu: {error}"
    try:
        tricked = who("dona' --", "x") or who("x", "' OR '1'='1")
    except (sqlite3.Error, sqlite3.Warning, ValueError):
        tricked = "erro"
    return "Funciona para a Ana, mas uma aspa digitada ainda muda o comando." if tricked else ""


class _Site(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows, reusing the address would let another program share the port.
    allow_reuse_address = False

    def __init__(self, port: int, solved: set[str]):
        self.solved = solved
        super().__init__(("127.0.0.1", port), _Page)


class _Page(BaseHTTPRequestHandler):
    server: _Site
    timeout = 15

    def log_message(self, *_args) -> None:
        pass  # A program without a console has nowhere to write.

    def do_GET(self) -> None:
        port = self.server.server_address[1]
        # Another site could point its own name here. Only the local names are answered.
        if self.headers.get("Host", "") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            self.send_error(403)
            return
        # Nor may a page of another site send the person here with an attack already written.
        if self.headers.get("Sec-Fetch-Site", "none") not in {"none", "same-origin"}:
            self.send_error(403)
            return
        address = urlsplit(self.path)
        self.query = {key: values[0] for key, values in parse_qs(address.query, keep_blank_values=True).items()}
        try:
            cookies = SimpleCookie(self.headers.get("Cookie", ""))
        except CookieError:
            cookies = SimpleCookie()
        self.role = cookies[ROLE].value if ROLE in cookies else ""
        self.fixed = FIXED in cookies and cookies[FIXED].value == "1"
        page = {
            "/": self.home, "/robots.txt": self.robots, "/painel-antigo": self.panel, "/entrar": self.enter,
            "/pedido": self.order, "/busca": self.search, "/cozinha": self.kitchen, "/versao": self.version,
        }.get(address.path)
        if page:
            page()
        else:
            self.show("Página não encontrada", "<p>Não há nada aqui.</p>", status=404)

    def send(self, body: str, status: int = 200, kind: str = "text/html", headers: tuple[tuple[str, str], ...] = ()) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def show(self, title: str, body: str, solved: str = "", status: int = 200, headers=()) -> None:
        if solved:
            self.server.solved.add(solved)
            challenge = next(item for item in CHALLENGES if item.key == solved)
            body = f'<div class="win"><b>Desafio resolvido: {escape(challenge.title)}</b><br>{escape(challenge.lesson)}</div>{body}'
        version = "corrigida" if self.fixed else "vulnerável"
        self.send(
            f'<!doctype html><html lang="pt-BR"><meta charset="utf-8"><title>{escape(title)}</title><style>{STYLE}</style>'
            '<nav><a href="/">Início</a><a href="/entrar">Entrar</a><a href="/pedido?id=3">Meu pedido</a>'
            '<a href="/busca">Busca</a><a href="/cozinha">Cozinha</a></nav>'
            f"<h1>{escape(title)}</h1>{body}<hr><p>Versão {version}. "
            f'<a href="/versao?corrigida={int(not self.fixed)}">Trocar para a versão {"vulnerável" if self.fixed else "corrigida"}</a></p></html>',
            status, headers=headers,
        )

    def redirect(self, address: str, *cookies: str) -> None:
        self.send("", 303, headers=(("Location", address), *(("Set-Cookie", cookie) for cookie in cookies)))

    def home(self) -> None:
        rows = "".join(
            f"<li>{'✔' if item.key in self.server.solved else '○'} <b>{escape(item.title)}</b>: {escape(item.goal)}"
            f"<details><summary>Dica</summary>{escape(item.hint)}</details></li>"
            for item in CHALLENGES
        )
        self.show(
            "Lanchonete do Treino",
            "<p>Este site tem falhas de propósito e só abre neste computador. Você é a Ana, uma cliente. "
            "Resolva os desafios, depois troque para a versão corrigida e repita o ataque para ver a defesa.</p>"
            f"<ul style='list-style:none;padding:0'>{rows}</ul>",
        )

    def version(self) -> None:
        self.redirect("/", f"{FIXED}={int(self.query.get('corrigida') == '1')}; Path=/; HttpOnly; SameSite=Lax")

    def robots(self) -> None:
        hidden = "" if self.fixed else "Disallow: /painel-antigo\n"
        self.send(f"User-agent: *\n{hidden}", kind="text/plain")

    def panel(self) -> None:
        if self.fixed:
            self.show("Página não encontrada", "<p>O painel antigo foi removido.</p>", status=404)
        else:
            self.show("Painel antigo", "<p>Ninguém lembrava que esta página existia.</p>", "recon")

    def enter(self) -> None:
        body = (
            '<form><label>Nome<br><input name="nome"></label><br><label>Senha<br><input name="senha" type="password"></label>'
            "<br><button>Entrar</button></form><p>Ana usa a senha suco123.</p>"
        )
        if "nome" not in self.query:
            self.show("Entrar", body)
            return
        name, password = self.query["nome"], self.query.get("senha", "")
        who, command = login(name, password, self.fixed)
        body += f"<p>{f'Você entrou como <b>{escape(who)}</b>.' if who else 'Nome ou senha errados.'}</p>"
        body += f"<p>O comando que o site mandou ao banco:</p><pre>{escape(command)}</pre>"
        won = who == "dona" and not self.fixed and "'" in name + password
        cookie = (("Set-Cookie", f"{ROLE}=cliente; Path=/; SameSite=Lax"),) if who else ()
        self.show("Entrar", body, "sqli" if won else "", headers=cookie)

    def order(self) -> None:
        number = self.query.get("id", "")
        owner, text = ORDERS.get(int(number) if number in {"1", "2", "3"} else 0, ("", ""))
        if not owner:
            self.show("Pedido", "<p>Esse pedido não existe.</p>", status=404)
        elif owner != "ana" and self.fixed:
            self.show("Pedido", "<p>Esse pedido não é seu.</p>", status=403)
        else:
            self.show(f"Pedido {number}", f"<p>Cliente: {owner}</p><p>{escape(text)}</p>", "idor" if owner == "dona" else "")

    def search(self) -> None:
        text = self.query.get("q", "")
        body = '<form><input name="q" aria-label="Buscar"><button>Buscar</button></form>'
        if text:
            body += f"<p>Nenhum lanche encontrado para: {escape(text) if self.fixed else text}</p>"
        won = bool(SCRIPT.search(text)) and not self.fixed
        self.show("Busca", body, "xss" if won else "")

    def kitchen(self) -> None:
        # The corrected site keeps the role on its side, where Ana is always a customer.
        if self.role == "cozinha" and not self.fixed:
            self.show("Cozinha", "<p>Receita secreta: uma pitada de canela no café.</p>", "cookie")
            return
        cookie = () if self.role else (("Set-Cookie", f"{ROLE}=cliente; Path=/; SameSite=Lax"),)
        self.show("Cozinha", "<p>Só a equipe da cozinha entra aqui. O seu papel é cliente.</p>", status=403, headers=cookie)


class PracticeSite:
    """Turns the training site on and off."""

    def __init__(self, port: int = PORT):
        self.port = port
        self.solved: set[str] = set()
        self._server: _Site | None = None
        self._lock = Lock()

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}" if self._server else ""

    def start(self) -> str:
        with self._lock:
            if not self._server:
                try:
                    self._server = _Site(self.port, self.solved)
                except OSError as error:
                    raise ValidationError(f"A porta {self.port} já está em uso por outro programa.") from error
                Thread(target=self._server.serve_forever, name="site-de-treino", daemon=True).start()
            return self.address

    def stop(self) -> None:
        with self._lock:
            if self._server:
                self._server.shutdown()
                self._server.server_close()
                self._server = None
