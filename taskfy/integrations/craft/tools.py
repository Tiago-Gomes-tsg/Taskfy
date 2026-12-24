"""Runs the command-line side of PdfCraft, PhotoCraft and SoundCraft.

Every function writes only inside `work`, an empty folder, and returns the files it made.
"""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path

from taskfy.core.errors import ValidationError

TIMEOUT_SECONDS = 60 * 60
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
PAGES = re.compile(r"\d+(-\d+)?(,\d+(-\d+)?)*")


def run(program: Path, *arguments: object) -> str:
    try:
        done = subprocess.run(
            [str(program), *map(str, arguments)],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_SECONDS,
            creationflags=NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValidationError("A operação demorou demais e foi interrompida.") from exc
    except OSError as exc:
        raise ValidationError("Não foi possível abrir o programa. Instale de novo na aba Programas.") from exc
    if done.returncode:
        raise ValidationError(_reason(done.stderr))
    return done.stdout


def _reason(error: str) -> str:
    text = error.lower()
    if "password" in text or "encrypted" in text:
        return "O arquivo está protegido por senha."
    if match := re.search(r"page (\d+) does not exist", text):
        return f"O PDF não tem a página {match.group(1)}."
    lines = [line for line in error.strip().splitlines() if line.strip()]
    return f"O programa não conseguiu ler ou gravar o arquivo. {lines[-1][:200] if lines else ''}".strip()


def pdf_join(cli: Path, files: Sequence[Path], work: Path) -> list[Path]:
    target = work / f"{files[0].stem} - juntado.pdf"
    run(cli, "combine", *files, "--out", target)
    return [target]


def pdf_split(cli: Path, files: Sequence[Path], work: Path, every: int = 1) -> list[Path]:
    if every < 1:
        raise ValidationError("Informe pelo menos 1 página por arquivo.")
    folder = work / f"{files[0].stem} - separado"
    folder.mkdir()
    run(cli, "split", files[0], "--every", every, "--out-dir", folder)
    return [folder]


def pdf_extract(cli: Path, files: Sequence[Path], work: Path, pages: str = "") -> list[Path]:
    pages = re.sub(r"\s", "", pages)
    if not PAGES.fullmatch(pages):
        raise ValidationError("Escreva as páginas assim: 1, 3, 5-8")
    target = work / f"{files[0].stem} - páginas {pages}"[:120].rstrip()
    target = target.with_name(f"{target.name}.pdf")
    run(cli, "extract", files[0], "--pages", pages, "--out", target)
    return [target]


def pdf_shrink(cli: Path, files: Sequence[Path], work: Path) -> list[Path]:
    results = []
    for index, file in enumerate(files):
        made = _batch(cli, file, work / str(index), "optimize")
        results.append(made.rename(made.with_name(f"{file.stem} - menor.pdf")))
    return results


def images_to_pdf(cli: Path, files: Sequence[Path], work: Path) -> list[Path]:
    pages = work / "paginas"
    pages.mkdir()
    # One at a time: images of the same name in different folders must not replace each other.
    made = [_batch(cli, file, pages / str(index), "convert") for index, file in enumerate(files)]
    target = work / f"{files[0].stem}.pdf"
    if len(made) == 1:
        made[0].rename(target)
    else:
        run(cli, "combine", *made, "--out", target)
    return [target]


def _batch(cli: Path, file: Path, folder: Path, step: str) -> Path:
    folder.mkdir()
    report = run(cli, "batch", file, "--steps", step, "--out-dir", folder)
    made = next(folder.glob("*.pdf"), None)
    if made is None:
        raise ValidationError(f"Não consegui converter {file.name}. {_batch_error(report)}".strip())
    return made


def _batch_error(report: str) -> str:
    try:
        entry = json.loads(report)["files"][0]
        return _reason(str(entry.get("error") or entry.get("reason") or ""))
    except (ValueError, LookupError, TypeError, AttributeError):
        return ""


def images_convert(
    cli: Path, files: Sequence[Path], work: Path, extension: str = "jpg", side: int = 0
) -> list[Path]:
    results = []
    for index, file in enumerate(files):
        folder = work / str(index)
        folder.mkdir()
        target = folder / f"{file.stem}{f' - {side}px' if side else ''}.{extension}"
        quality = () if extension == "png" else ("--quality", 85)
        if side:
            size = json.dumps({"width": side, "height": side, "dontEnlarge": True})
            run(cli, "run", file, "--cmd", "file.automate.fitImage", "--params", size, "--out", target, *quality)
        else:
            run(cli, "convert", file, target, *quality)
        results.append(target)
    return results


def audio_convert(
    cli: Path, files: Sequence[Path], work: Path, extension: str = "wav", normalize: bool = False
) -> list[Path]:
    results = []
    for index, file in enumerate(files):
        folder = work / str(index)
        folder.mkdir()
        target = folder / f"{file.stem}.{extension}"
        run(cli, "convert", file, target, "--bit-depth", 16, *(("--normalize",) if normalize else ()))
        results.append(target)
    return results
