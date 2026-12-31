"""What a person can do on the screens, the agent can do too, unless it is written here why not.

When this fails, a screen has gained something that no tool reaches. Give it to a tool in
`taskfy/integrations/agents/tools_*.py` (a new field of a tool that exists weighs less than a new tool), or say in
LEFT_OUT or NOT_ASKED why it stays with the person.
"""

from __future__ import annotations

import ast
import inspect
import re
from dataclasses import fields
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

ROOT = Path(__file__).parents[1] / "taskfy"
TOOL_FILES = [*sorted(ROOT.glob("integrations/agents/tools_*.py")), ROOT / "ui/agent_hands.py", ROOT / "ui/agent_house.py", ROOT / "ui/agent_screen.py"]


def _attribute(node: ast.AST) -> str:
    return node.attr if isinstance(node, ast.Attribute) else ""


class Calls(ast.NodeVisitor):
    """Which methods of which services a file uses, following names such as `money = self.services.money_service`."""

    def __init__(self, services: set[str], used: dict):
        self.services, self.used, self.names = services, used, {}

    def _function(self, node) -> None:
        before = dict(self.names)
        for item in ast.walk(node):
            if isinstance(item, ast.Assign):
                for target in item.targets:
                    pairs = [(target, item.value)]
                    if isinstance(target, ast.Tuple) and isinstance(item.value, ast.Tuple):
                        pairs = zip(target.elts, item.value.elts, strict=False)
                    for name, value in pairs:
                        if isinstance(name, ast.Name) and _attribute(value) in self.services:
                            self.names[name.id] = _attribute(value)
        self.generic_visit(node)
        self.names = before

    visit_FunctionDef = visit_Lambda = _function  # noqa: N815

    def _service(self, node: ast.AST) -> str:
        if isinstance(node, ast.Name):
            return self.names.get(node.id, "")
        name = _attribute(node)
        # Kept by AgentHands under a shorter name.
        name = {"focus": "focus_service"}.get(name, name)
        return name if name in self.services else ""

    def visit_Attribute(self, node) -> None:  # noqa: N802
        if service := self._service(node.value):
            self.used.setdefault((service, node.attr), [])
        self.generic_visit(node)

    def visit_Call(self, node) -> None:  # noqa: N802
        if isinstance(node.func, ast.Attribute) and (service := self._service(node.func.value)):
            self.used.setdefault((service, node.func.attr), []).append(
                (len(node.args), {item.arg for item in node.keywords}, any(isinstance(item, ast.Starred) for item in node.args))
            )
        self.generic_visit(node)


def _used_by_tools(services: set[str]) -> dict:
    used: dict = {}
    for file in TOOL_FILES:
        Calls(services, used).visit(ast.parse(file.read_text(encoding="utf-8")))
    return used


def _screens() -> str:
    return "\n".join(file.read_text(encoding="utf-8") for file in ROOT.glob("ui/**/*.py") if file not in TOOL_FILES)


# What stays with the person, and why. The names are separated by spaces.
LEFT_OUT = {
    "agent_service": {
        "escolhe a IA, as contas, os limites e as permissões dela":
            "ask check_limits claude_in_reach claude_program create_thread default_engine engine_state finish_step gemini_model hermes_settings "
            "install_hermes install_local installed_engines local_folder login modes month_tokens monthly_limit name offer open_agent plan_limits "
            "remember_offer remove_gemini remove_local require_online reserve reserve_alone save_gemini save_hermes set_agent set_monthly_limit "
            "set_start_mode sign_in_server start_mode starts_light update_thread usage use_vault list_profiles",
        "é a própria conversa que ela está tendo":
            "add_message branch_thread bring_sessions keep_attachment keep_limits limit_reached list_messages list_sessions note_claude record_usage",
        "apaga conversas inteiras": "delete_project delete_thread",
    },
    "backup_service": {"troca todos os dados de uma vez": "restore_backup", "roda sozinho": "create_daily_copy"},
    "accounts": {
        "passa senhas de um aparelho para outro":
            "answer_offer give_to given_to gives_to look missing_sign_in names offers promise refused stop_taking takes_from",
    },
    "money_lock": {"é a senha de Finanças, que só a pessoa liga, desliga e digita": "change close is_open on open recover turn_off turn_on"},
    "discord_service": {"conecta uma conta": "client_id close configured connect disconnect"},
    "evolution": {
        "são as travas da Autoevolução":
            "add_idea approve check_updates confirm_start diff discard go_back improve left listen prepare_python python restart_pending restore "
            "review set_automatic set_free set_limit set_python set_repository state stop stop_everything tick used wait wake",
    },
    "github_service": {"conecta uma conta": "connect connect_alerts connected disconnect login"},
    "google_auth": {
        "conecta uma conta": "call can changed configure_client_secret connect connected_email disconnect has_client_secret is_connected parts",
    },
    "google_drive": {"manda todos os dados para fora": "available upload_backup"},
    "home_service": {"conecta uma conta": "address connect disconnect keep"},
    "link": {
        "decide quais aparelhos entram e o que a IA vê":
            "answer_knock ask_to_join chosen_folders enabled invitation join keep_out nearby open_code remove_device set_enabled share_folder "
            "taken_out unshare_folder",
        "funciona por baixo das telas":
            "ask bring_back brought_by fetch_file has_unknown_origin listen received refresh_soon request running saw scan_library start stop stream_url tell",
    },
    "material_service": {
        "é a marca Só para mim": "set_for_ai",
        "escolhe a pasta": "choose",
        "é o vídeo aberto na tela": "address by_key can_read cancel close jobs keep_place move needs_voice next_of path",
    },
    "notebook_service": {
        "só diz na tela se a nota ainda está na pasta": "note_stamp",
        "é a marca Só para mim": "set_for_ai",
        "ela faz na conversa, com buscar_no_caderno e criar_cartoes": "ask context read suggest_cards summarize",
        "é a lista de livros da tela": "available_books",
    },
    "obs_service": {"conecta um programa": "close configured connect disconnect"},
    "reading_service": {"instala código de outras pessoas, então só a pessoa escolhe": "add_extension_store"},
    "security_service": {
        "mexe com senhas": "password",
        "é treino de ataque e defesa, feito pela pessoa":
            "answer choose_openhack clear_history defend defense_ready discover exercise exercise_file history install_defense network "
            "openhack_command read remove_defense room_steps scan scripts start_openhack start_practice stop_openhack target",
    },
    "shared_notes": {"junta as notas de dois aparelhos": "accept_missing bring_back join place state waiting"},
    "spotify_service": {
        "as regras do Spotify não deixam uma IA controlar":
            "add_to_queue client_id connect connected devices disconnect is_liked move_to next pause play playing playlists previous recent search "
            "seek set_liked set_shuffle set_volume top tracks",
    },
    "steam_service": {"conecta uma conta": "connect disconnect"},
    "task_service": {"apaga de vez": "permanently_delete_task"},
    "voice_service": {"instala um programa ou usa o microfone": "answers cancel_install ear install install_call missing ready remove understand"},
    "workshop_service": {
        "instala e remove programas": "begin_install cancel_all cancel_install finish_install install newer_versions remove version",
        "é a janela do programa dentro da página": "change_colors follows_live open",
    },
    "world_service": {"guarda uma credencial": "has_norway remove_norway set_norway"},
    # The gym has its own work under way.
    "gym_service": {
        "registrar_serie guarda e ainda conta para a tarefa": "record",
        "é da página Academia": "bests change_set earned guess misplaced move_item photos remove_item remove_set set_load set_muscle set_photo suggestion undo",
    },
}  # fmt: skip
# Reached in another way, or only what the screen shows.
NOT_ASKED = {
    "achievement_service": "fresh",
    "anime_service": "add_folder cover save_position servers session source_page target",  # `add` takes a folder too.
    "body_service": "before calculated changes days history notes remove remove_day sheet",  # ver_relatorio and anotar_corpo.
    # A whole folder takes minutes and shows how it goes. The agent adds one file at a time, and listar_livros says the folders.
    "book_service": "add_file collections extract_preview file_of files_elsewhere folders import_many importable in_order is_missing last_read sync_library",
    "briefing_service": "greeting text",
    "care_service": "change history volumes warn_limit watch",
    "flashcard_service": "create_card create_deck get_or_create_deck next_interval review_summary",
    "focus_service": "heartbeat recover suspend",
    "gmail": "available",
    "google_calendar": "available open_event sync_task",  # criar_evento and mudar_evento.
    "cardio_service": "discard exercise",  # registrar_serie ends it, and the set is deleted with a confirmation.
    "gym_service": "done_in has_weights minutes records swap_of",  # ver_academia says the mark of the day.
    "home_service": "state turn",
    "homework_service": "items",
    "money_service": "guess save_typed to_pay",  # lancar_dinheiro.
    "notification_service": "backup_completed create google_sync_completed scan_deadlines",
    "obs_service": "recording scenes",
    "profile_service": "get_profile",
    "rates_service": "stale",
    "reading_service": "cover is_extensions missing_suggestions opens_as_pages page pages prefer_text read_next save_page saved_books",
    "routine_service": "extras programs routine",
    "schedule_service": "block crossing reminders save_subject subject task_for",  # guardar_materias.
    "settings_service": "get get_int",
    "steam_service": "cover folder",
    "task_service": "follow_up gym_note set_status undo upcoming",  # editar_tarefa.
    "task_template_service": "get list_templates",  # Fixed examples that fill the form.
    "tools_service": "connect device_facts devices facts results",
    "wallpaper_service": "current is_open open_program",
    "workout_days": "move",  # trocar_treino_do_dia with `repoe`.
    "workout_tasks": "days_away ended finished forget link_of move note reader task_of ticked trained",  # It follows registrar_serie and marcar_etapa.
    "world_service": "enable enabled route",  # mudar_ajuste.
    "worth_service": "loose",
}
# Optional fields that no tool gives, as method.field.
FIELDS_LEFT_OUT = {
    "agent_service": "save_project.agent",
    "anime_service": "add.username add.password",
    "backup_service": "create_local_backup.target_dir",
    "book_service": "import_book.copy_file list_books.kinds read_text.force_refresh",
    "category_service": "create_category.icon_name",
    "flashcard_service": "list_cards.search",
    "gamification_service": "snapshot.dashboard",
    "workout_days": "swap.makes_up",  # `repoe`, which goes to make_up.
    "workout_end": "training.workout_id",  # finalizar_treino gives it to finish.
    "gym_service": "exercises.archived last_time.before workout_for.day",
    "achievement_service": "create.earned undo.value",
    "material_service": "use.for_ai",
    "notebook_service": "add_file.for_ai add_file.material",
    "priority_service": "create_priority.icon_name",
    "profile_service": "update_profile.privacy_mode",
    "reading_service": "add_repository.username add_repository.password open_feed.url",
    "schedule_service": "subjects.archived",
    "settings_service": "get_bool.default",
    "task_service": "list_tasks.status list_tasks.category_id list_tasks.priority_id list_tasks.include_deleted list_tasks.limit",
}
# How the program works inside, and never a choice of the person.
INSIDE = {"now", "today", "at", "after", "progress", "cancelled"}


@pytest.fixture(scope="module")
def services(tmp_path_factory):
    from tests.test_live import AppConfig, build_services

    made = build_services(AppConfig.for_testing(tmp_path_factory.mktemp("dados")))
    return {name: item for name, item in vars(made).items() if type(item).__module__.startswith("taskfy")}


def _methods(service) -> dict:
    return {name: item for name, item in inspect.getmembers(type(service), inspect.isfunction) if not name.startswith("_")}


def _said(name: str) -> set[str]:
    return set(NOT_ASKED.get(name, "").split()) | {item for names in LEFT_OUT.get(name, {}).values() for item in names.split()}


def test_every_action_of_the_screens_is_reached(services):
    used, screens, forgotten = _used_by_tools(set(services)), _screens(), []
    for name, service in services.items():
        for method in _methods(service):
            if (name, method) not in used and method not in _said(name) and re.search(rf"\.{method}\b", screens):
                forgotten.append(f"{name}.{method}")
    assert not forgotten, f"As telas fazem e a IA não alcança: {', '.join(forgotten)}. {__doc__}"


def test_every_field_of_the_actions_is_reached(services):
    used, screens, forgotten = _used_by_tools(set(services)), _screens(), []
    for name, service in services.items():
        for method, function in _methods(service).items():
            calls = used.get((name, method))
            if not calls or not re.search(rf"\.{method}\b", screens):
                continue
            for place, field in enumerate(list(inspect.signature(function).parameters.values())[1:]):
                given = any(
                    every or field.name in named or None in named or (field.kind is not field.KEYWORD_ONLY and place < count)
                    for count, named, every in calls
                )
                if not (given or field.default is field.empty or field.name in INSIDE or f"{method}.{field.name}" in FIELDS_LEFT_OUT.get(name, "").split()):
                    forgotten.append(f"{name}.{method}({field.name})")
    assert not forgotten, f"Um campo novo que a IA não preenche: {', '.join(forgotten)}. {__doc__}"


def test_what_is_left_out_still_exists(services):
    """An old name in the lists would hide a new one."""
    for name in {*LEFT_OUT, *NOT_ASKED}:
        assert name in services and not (wrong := _said(name) - set(_methods(services[name]))), (name, wrong)
    for name, items in FIELDS_LEFT_OUT.items():
        for item in items.split():
            method, _, field = item.partition(".")
            assert field in inspect.signature(_methods(services[name])[method]).parameters, f"{name}.{item}"


def test_every_field_of_a_task_is_reached():
    from taskfy.core.models.entities import Task

    source = (ROOT / "integrations/agents/tools_more.py").read_text(encoding="utf-8") + (ROOT / "integrations/agents/tools_manage.py").read_text(encoding="utf-8")
    # Kept by the program, or read from another table.
    kept = """id actual_minutes timer_enabled created_at updated_at completed_at archived_at deleted_at google_calendar_event_id sync_status
        category_name category_color priority_name priority_color priority_weight subtask_count completed_subtask_count linked_book_id linked_book_title
        linked_book_kind icon_name start_datetime"""
    outside = "sync_enabled"  # Goes to Google: criar_evento asks for it by its name.
    forgotten = [item.name for item in fields(Task) if item.name not in f"{kept} {outside}".split() and f'"{item.name}"' not in source]
    assert not forgotten, f"Campos da tarefa sem ferramenta: {forgotten}. {__doc__}"


def test_every_setting_of_the_screens_is_reached():
    from taskfy.integrations.agents.tools_server import ADJUSTMENTS

    # Privacy stays with the person, and the colour is of mudar_aparencia.
    person = {"privacy.block_external", "privacy.offline_mode", "ui.accent"}
    pages = [ROOT / "ui/pages/settings_page.py", ROOT / "ui/pages/world_page.py", ROOT / "ui/components/ambient_player.py"]
    found = {key for page in pages for key in re.findall(r'"((?:audio|notifications|privacy|runtime|threat|ui|world|agent)\.[a-z_]+)"', page.read_text(encoding="utf-8"))}
    tools = "\n".join(file.read_text(encoding="utf-8") for file in TOOL_FILES)
    forgotten = [key for key in sorted(found - person - set(ADJUSTMENTS.values())) if f'"{key}"' not in tools]
    assert found and not forgotten, f"Ajustes que a IA não alcança: {forgotten}. {__doc__}"


def test_every_action_of_the_player_is_reached():
    from taskfy.ui.audio_controller import AudioController

    tools = "\n".join(file.read_text(encoding="utf-8") for file in TOOL_FILES)
    # `clear_playlist` sends every song to the trash at once, and the rest is of the screen.
    person = {"clear_playlist", "reorder_playlist", "seek", "release", "reload_playlist", "is_playing", "current_track", "current_label", "playlist_paths", "volume"}
    missing = [name for name in vars(AudioController) if not name.startswith("_") and inspect.isfunction(vars(AudioController)[name])
               and name not in person and not re.search(rf"audio\.{name}\b", tools)]  # fmt: skip
    assert not missing, f"O player ganhou {missing}. {__doc__}"
