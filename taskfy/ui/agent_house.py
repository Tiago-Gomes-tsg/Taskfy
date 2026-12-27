"""What an agent does with the house, Discord, OBS, the routines, the Steam games, the music queue and the other devices."""

from __future__ import annotations

from pathlib import Path

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.persona import LONGEST_NAME, NAME_SETTING, clean_name
from taskfy.core.services.care_service import WARN_MOST
from taskfy.core.services.routine_service import ICONS
from taskfy.core.text import fold
from taskfy.integrations.agents.tools_house import GAME_ACTIONS, LIVE_ACTIONS, MICS, RECORDS
from taskfy.integrations.agents.tools_more import only
from taskfy.integrations.system import control
from taskfy.ui.audio_controller import track_title
from taskfy.ui.threat import mode, voice


def _name(item) -> str:
    return item["name"] if isinstance(item, dict) else item.name


class HouseHands:
    """Part of AgentHands. The names of the methods are the names of the tools in `tools_house`."""

    # The house

    def _house(self) -> list[dict]:
        house = self.window.services.home_service
        if not house.configured():
            raise ValidationError("A casa não está conectada. A pessoa conecta o Home Assistant na página Casa.")
        return house.devices()

    def ver_casa(self) -> str:
        lines = []
        for item in self._house():
            state = "sem resposta" if not item["available"] else "cena" if item["kind"] == "scene" else "ligado" if item["on"] else "desligado"
            lines.append(f"{item['name']}: {state}")
        return "\n".join(lines) or "Nenhum aparelho no Home Assistant."

    def ligar_na_casa(self, nome: str, ligado: bool) -> str:
        found = only(nome, self._house(), _name, "Aparelho da casa")
        self.window.services.home_service.turn_one(found["id"], bool(ligado))
        return f"{found['name']}: " + ("cena usada." if found["kind"] == "scene" else "ligado." if ligado else "desligado.")

    # Discord and OBS

    def ver_discord_e_obs(self) -> str:
        discord, studio = self.window.services.discord_service.state(), self.window.services.obs_service.state()
        lines = []
        for name, seen in (("Discord", discord), ("OBS", studio)):
            if not seen["configured"]:
                lines.append(f"{name}: não está conectado. A pessoa conecta em Discord e OBS.")
            elif not seen["open"]:
                lines.append(f"{name}: {seen['problem'] or 'fechado'}")
        if discord["open"]:
            lines.append(f"Discord: microfone {'desligado' if discord['muted'] else 'ligado'}")
        if studio["open"]:
            lines.append(f"OBS: cena {studio['scene']}. Cenas: {'; '.join(studio['scenes'])}")
            lines.append(f"OBS: {'gravando' if studio['recording'] else 'sem gravar'}")
            lines += [f"OBS: microfone {item['name']} {'desligado' if item['muted'] else 'ligado'}" for item in studio["mics"]]
        return "\n".join(lines)

    def controlar_discord_e_obs(self, acao: str, nome: str = "") -> str:
        if acao not in LIVE_ACTIONS:
            raise ValidationError(f"Ações: {', '.join(LIVE_ACTIONS)}.")
        obs = self.window.services.obs_service
        if acao == "trocar_cena":
            scene = only(nome, obs.state()["scenes"], str, "Cena")
            obs.use_scene(scene)
            return f"Cena do OBS: {scene}"
        if acao in ("gravar", "parar_de_gravar"):
            obs.record(acao == "gravar")
            return "O OBS está gravando." if acao == "gravar" else "O OBS parou de gravar."
        muted = acao == "desligar_microfone"
        if nome.strip() and fold(nome.strip()) != "discord":
            found = only(nome, obs.state()["mics"], _name, "Microfone do OBS")["name"]
            obs.mute(found, muted)
        else:
            found = "Discord"
            self.window.services.discord_service.mute(muted)
        return f"Microfone {found}: {'desligado' if muted else 'ligado'}."

    # Routines

    def montar_rotina(
        self,
        nome: str,
        novo_nome: str = "",
        programas: list[str] | None = None,
        volume: int | None = None,
        papel_de_parede: str | None = None,
        cena: str | None = None,
        gravacao: str | None = None,
        microfone: str | None = None,
        casa: list[dict] | None = None,
        desenho: str = "",
    ) -> str:
        service = self.window.services.routine_service
        before = next((item for item in service.routines() if fold(item.name) == fold(nome.strip())), None)
        for value, known in ((gravacao, RECORDS), (microfone, MICS)):
            if value is not None and value not in known:
                raise ValidationError(f"Use {', '.join(known)}.")
        icons = {fold(name): key for key, name in ICONS.items()}
        if desenho and fold(desenho) not in icons:
            raise ValidationError(f"Desenhos: {', '.join(icons)}.")
        if programas is None:
            programs = [item["id"] for item in before.programs] if before else []
        else:
            menu = control.programs() if programas else []
            programs = [only(name, menu, _name, "Programa")["id"] for name in programas]
        if papel_de_parede is None:
            paper = before.wallpaper["id"] if before and before.wallpaper else ""
        elif papel_de_parede.strip():
            paper = only(papel_de_parede, service.wallpapers(), lambda item: item["title"], "Papel de parede")["id"]
        else:
            paper = ""
        home = None
        if casa is not None:
            devices = self._house() if casa else []
            home = []
            for item in casa:
                found = only(str(item.get("nome", "")), devices, _name, "Aparelho da casa")
                home.append({"id": found["id"], "name": found["name"], "on": bool(item.get("ligado"))})
        made = service.save(
            name=novo_nome.strip() or (before.name if before else nome),
            icon=icons[fold(desenho)] if desenho else before.icon if before else "routine",
            programs=programs,
            volume=(before.volume if before else None) if volume is None else None if int(volume) < 0 else int(volume),
            wallpaper=paper,
            scene=cena,
            record=None if gravacao is None else RECORDS[gravacao],
            mic=None if microfone is None else MICS[microfone],
            home=home,
            routine_id=before.id if before else "",
        )
        return f"Rotina {made.name} {'mudada' if before else 'criada'}: {made.summary()}"

    # Steam

    def mudar_jogo(self, acao: str, nome: str = "") -> str:
        if acao not in GAME_ACTIONS:
            raise ValidationError(f"Ações: {', '.join(GAME_ACTIONS)}.")
        steam = self.window.services.steam_service
        if acao == "atualizar_lista":
            if not steam.has_key():
                raise ValidationError("A lista completa precisa da chave da Steam, que a pessoa cadastra na página Jogos.")
            return f"{steam.update_library()} jogos na sua conta da Steam."
        hidden, games = steam.hidden(), steam.games()
        found = only(nome, [game for game in games if game.id in hidden] if acao == "mostrar" else games, _name, "Jogo")
        if acao == "instalar":
            steam.install(found.id)
            return f"Pedi à Steam para instalar {found.name}. A confirmação é na janela dela."
        if acao == "abrir_na_loja":
            steam.open_store(found.id)
            return f"Abrindo {found.name} na loja da Steam."
        steam.set_hidden(found.id, acao == "esconder")
        return f"{found.name}: {'escondido' if acao == 'esconder' else 'de volta à lista'}."

    # Music and files

    def mudar_fila(self, acao: str, nome: str) -> str:
        if acao == "tirar":
            queue = [(index, track_title(track)) for index, track in enumerate(self.audio.playlist)]
            index, title = only(nome, queue, lambda item: item[1], "Música da fila")
            self.audio.remove_track(index)
            return f"Fora da fila: {title}"
        if acao != "adicionar":
            raise ValidationError("Use adicionar ou tirar.")
        item, path = self._file_here(nome)
        copies, repeated, _refused = self.audio.import_files([path])
        if not copies:
            raise ValidationError(f"{item.name} já está na fila." if repeated else f"{item.name} não é uma música que o Taskfy toca.")
        self.audio.enqueue(copies)
        return f"Na fila: {track_title(copies[0])}"

    def _file_here(self, name: str) -> tuple:
        """A shared file that is in this computer, and where it is."""
        item = self._file(name)
        copy = item.copy_on(self.window.services.link.device_id)
        if not copy or not Path(copy.path).is_file():
            raise NotFoundError(f"{item.name} não está neste computador. Use baixar_arquivo antes.")
        return item, Path(copy.path)

    def enviar_arquivo(self, nome: str, aparelho: str) -> str:
        link = self.window.services.link
        item, path = self._file_here(nome)
        peer = only(aparelho, link.devices(), _name, "Aparelho")
        if not link.online(peer.device_id):
            raise TaskfyError(f"{peer.name} não está ligado agora.")
        link.send_file(peer.device_id, path)
        return f"{item.name} enviado para {peer.name}."

    # Settings that take a value

    def _globe_follows(self, key: str) -> None:
        if key.startswith("world.") and (page := self.window.pages.open("world")):
            page.refresh()

    def _set_value(self, name: str, value: str) -> str:
        settings = self.window.services.settings_service

        def amount(least: int, most: int) -> int:
            if not value.isdecimal() or not least <= int(value) <= most:
                raise ValidationError(f"O valor vai de {least} a {most}.")
            return int(value)

        def choice(options: dict[str, str]) -> str:
            if fold(value) not in options:
                raise ValidationError(f"Valores: {', '.join(options)}.")
            return options[fold(value)]

        if name == "aviso_de_disco_cheio":
            self.window.services.care_service.set_warn_limit(amount(0, WARN_MOST))
        elif name == "nome_da_ia":
            if not value or len(value) > LONGEST_NAME:
                raise ValidationError(f"O nome tem de 1 a {LONGEST_NAME} letras.")
            settings.set(NAME_SETTING, clean_name(value))
        elif name == "antecedencia_dos_avisos":
            settings.set("notifications.lead_minutes", str(amount(5, 24 * 60)))
        elif name == "frequencia_do_modo_ameaca":
            settings.set(mode.PACE, choice({fold(text): key for key, (text, *_rest) in mode.PACES.items()}))
        elif name == "jogo_do_modo_ameaca":
            settings.set(mode.GAME, choice({"sortear": ""} | {fold(text): key for key, (text, _best) in mode.GAMES.items()}))
        elif name == "nome_deste_computador":
            self.window.services.link.rename(value)
        elif name == "pintura_do_globo":
            from taskfy.ui.world import (
                paint,  # It brings numpy, which the start of the program does not load.
            )

            settings.set("world.paint", choice({"nenhuma": ""} | {fold(scale.title): key for key, scale in paint.SCALES.items()}))
            self._globe_follows("world.paint")
        else:
            settings.set(voice.VOLUME, str(amount(0, 100)))
        self.window._page_changed()
        return f"{name.replace('_', ' ').capitalize()}: {value}."
