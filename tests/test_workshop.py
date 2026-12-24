from __future__ import annotations

import hashlib
import io
import os
import zipfile
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QPushButton
from test_reading_ui import wait, window  # noqa: F401

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.services.workshop_service import TOOLS, InstallCancelled
from taskfy.integrations.catalogs import client
from taskfy.integrations.craft import releases, tools
from taskfy.integrations.craft.programs import PROGRAMS


def package(key: str, note: str = "", inside: str = "pasta/") -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        for name in (f"{key}.exe", f"{key}-cli.exe", "portable.txt"):
            archive.writestr(f"{inside}{name}", note)
    return data.getvalue()


@pytest.fixture()
def github(monkeypatch):
    """Published packages, by program: (version, content, checksum or None)."""
    published: dict[str, tuple[str, bytes, str | None]] = {}

    def get(url, *_args, **_kwargs):
        key = url.split("/")[4]
        version, content, digest = published[key]
        if url.endswith("/releases/latest"):
            return b"", f"https://github.com/storytold/{key}/releases/tag/v{version}"
        name = releases.package_name(key, version)
        return f"{digest or hashlib.sha256(content).hexdigest()}  {name}\n".encode(), url

    def download(url, target, login=None, progress=None):
        progress(50)
        target.write_bytes(published[url.split("/")[4]][1])
        progress(100)

    monkeypatch.setattr(client, "get", get)
    monkeypatch.setattr(client, "download", download)
    return published


@pytest.fixture()
def workshop(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path)).workshop_service


@pytest.mark.parametrize("inside", ["pasta/", ""])
def test_install_update_and_remove(workshop, github, inside):
    github["pdfcraft"] = ("1.9.0", package("pdfcraft", "velho", inside), None)
    assert workshop.install("pdfcraft") == "1.9.0"
    assert workshop.version("pdfcraft") == "1.9.0"
    assert not (workshop.folder / "pdfcraft" / "portable.txt").exists()
    assert workshop.newer_versions() == {}

    github["pdfcraft"] = ("1.10.0", package("pdfcraft", "novo", inside), None)
    assert workshop.newer_versions() == {"pdfcraft": "1.10.0"}
    workshop.install("pdfcraft")
    assert (workshop.folder / "pdfcraft" / "pdfcraft.exe").read_text() == "novo"

    workshop.remove("pdfcraft")
    assert workshop.version("pdfcraft") == ""
    assert list(workshop.folder.iterdir()) == []


def test_a_package_that_does_not_match_keeps_the_installed_version(workshop, github):
    github["soundcraft"] = ("1.0.0", package("soundcraft"), None)
    workshop.install("soundcraft")
    github["soundcraft"] = ("2.0.0", package("soundcraft", "trocado"), "0" * 64)
    with pytest.raises(ValidationError, match="não confere"):
        workshop.install("soundcraft")
    assert workshop.version("soundcraft") == "1.0.0"
    assert workshop.progress == {}
    assert [item.name for item in workshop.folder.iterdir()] == ["soundcraft"]


def test_package_without_checksum_or_program_is_refused(workshop, github):
    github["soundcraft"] = ("1.0.0", package("outro"), None)
    with pytest.raises(ValidationError, match="não tem o programa"):
        workshop.install("soundcraft")
    github["soundcraft"] = ("1.0.0", package("soundcraft"), "sem-soma")
    with pytest.raises(ValidationError, match="conferência"):
        workshop.install("soundcraft")
    assert list(workshop.folder.iterdir()) == []


def test_install_can_be_cancelled_and_started_again(workshop, github):
    github["soundcraft"] = ("1.0.0", package("soundcraft"), None)
    workshop.begin_install("soundcraft")
    with pytest.raises(ValidationError, match="já está"):
        workshop.begin_install("soundcraft")
    workshop.cancel_install("soundcraft")
    with pytest.raises(InstallCancelled):
        workshop.finish_install("soundcraft")
    assert workshop.install("soundcraft") == "1.0.0"


@pytest.fixture()
def ready(workshop, github, monkeypatch):
    """Installed programs whose command line writes the arguments it got into the output."""
    for key in ("pdfcraft", "photocraft", "soundcraft"):
        github[key] = ("1.0.0", package(key), None)
        workshop.install(key)
    calls: list[list[str]] = []

    def run(_program, *arguments):
        words = list(map(str, arguments))
        calls.append(words)
        if "--out-dir" in words:
            folder = Path(words[words.index("--out-dir") + 1])
            (folder / f"{Path(words[1]).stem}.pdf").write_text("x")
        else:
            target = words[words.index("--out") + 1] if "--out" in words else words[2]
            Path(target).write_text("x")
        return ""

    monkeypatch.setattr(tools, "run", run)
    return calls


def test_results_stay_beside_the_original_and_never_replace_it(workshop, ready, tmp_path):
    source = tmp_path / "foto.jpg"
    source.write_text("original")
    first = workshop.run_tool("images_convert", [source], extension="jpg")
    second = workshop.run_tool("images_convert", [source], extension="jpg")
    assert [item.name for item in (*first, *second)] == ["foto (2).jpg", "foto (3).jpg"]
    assert source.read_text() == "original"


def test_same_name_in_two_folders_gives_two_results(workshop, ready, tmp_path):
    files = []
    for folder in ("a", "b"):
        (tmp_path / folder).mkdir()
        files.append(tmp_path / folder / "nota.pdf")
        files[-1].write_text("x")
    made = workshop.run_tool("pdf_shrink", files)
    assert [item.name for item in made] == ["nota - menor.pdf", "nota - menor (2).pdf"]
    assert workshop.run_tool("pdf_join", files)[0].name == "nota - juntado.pdf"
    assert workshop.run_tool("images_to_pdf", files)[0].name == "nota (2).pdf"
    assert workshop.run_tool("pdf_split", files[:1], every=2)[0].is_dir()


def test_tools_explain_what_is_wrong(workshop, ready, tmp_path):
    source = tmp_path / "a.pdf"
    with pytest.raises(NotFoundError):
        workshop.run_tool("pdf_shrink", [source])
    source.write_text("x")
    with pytest.raises(ValidationError, match="pelo menos 2"):
        workshop.run_tool("pdf_join", [source])
    for pages in ("", "abc", "1,,2", "--out x"):
        with pytest.raises(ValidationError, match="páginas assim"):
            workshop.run_tool("pdf_extract", [source], pages=pages)
    assert workshop.run_tool("pdf_extract", [source], pages="1, 3-4")[0].name == "a - páginas 1,3-4.pdf"
    workshop.remove("pdfcraft")
    with pytest.raises(NotFoundError, match="Instale o PdfCraft"):
        workshop.run_tool("pdf_shrink", [source])


def test_offline_mode_blocks_downloads(workshop, github):
    workshop.settings.set_bool("privacy.offline_mode", True)
    for action in (lambda: workshop.install("pdfcraft"), workshop.newer_versions):
        with pytest.raises(IntegrationUnavailableError):
            action()
    assert workshop.progress == {}


def test_every_tool_uses_a_known_program():
    assert {tool.program for tool in TOOLS} <= set(PROGRAMS)


def test_page_installs_and_offers_the_tools(window, github):  # noqa: F811
    github["soundcraft"] = ("1.0.0", package("soundcraft"), None)
    window.show_page("workshop")
    page = window.pages["workshop"]
    page.install("soundcraft")
    assert "soundcraft" in page.bars
    wait(lambda: not page.service.progress and "soundcraft" not in page.bars)
    assert page.service.version("soundcraft") == "1.0.0"
    texts = [item.accessibleName() for item in page.scrolls["tools"].findChildren(QPushButton)]
    assert "Escolher arquivos: Converter áudio" in texts
    assert "Ver programa: Juntar PDFs" in texts
