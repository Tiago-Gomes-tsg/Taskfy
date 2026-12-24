"""The programs of ArtCraft that Taskfy can install. All of them are free, MIT or Apache-2.0."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Program:
    key: str  # also the name of the repository, of the package and of the .exe
    name: str
    purpose: str
    megabytes: int  # approximate size of the download
    icon: str = "edit"

    @property
    def page(self) -> str:
        return f"https://github.com/storytold/{self.key}"


@dataclass(frozen=True, slots=True)
class Group:
    title: str
    programs: tuple[Program, ...]


GROUPS = (
    Group(
        "Documentos",
        (
            Program("pdfcraft", "PdfCraft", "Lê, edita, comenta e assina PDF.", 166, "book"),
            Program("wordcraft", "WordCraft", "Textos, no estilo do Word.", 175, "edit"),
            Program("gridcraft", "GridCraft", "Planilhas, no estilo do Excel.", 63, "table"),
            Program("deckcraft", "DeckCraft", "Apresentações de slides. Abre PowerPoint.", 111, "dashboard"),
            Program("designcraft", "DesignCraft", "Revistas, folhetos e cartazes.", 186, "copy"),
        ),
    ),
    Group(
        "Fotos e desenho",
        (
            Program("photocraft", "PhotoCraft", "Edita fotos em camadas. Abre PSD do Photoshop.", 216, "image"),
            Program("lightcraft", "LightCraft", "Organiza e revela fotos, inclusive RAW.", 161, "image"),
            Program("vectorcraft", "VectorCraft", "Logotipos e desenhos vetoriais.", 267, "edit"),
            Program("figcraft", "FigCraft", "Telas de sites e aplicativos.", 146, "kanban"),
            Program("fontcraft", "FontCraft", "Organiza e compara fontes.", 44, "list"),
        ),
    ),
    Group(
        "Vídeo, som e animação",
        (
            Program("filmcraft", "FilmCraft", "Editor de vídeo com linha do tempo.", 123, "play"),
            Program("soundcraft", "SoundCraft", "Grava, edita e mixa som em várias pistas.", 28, "music"),
            Program("effectcraft", "EffectCraft", "Efeitos e textos animados para vídeo.", 121, "play"),
            Program("anicraft", "AniCraft", "Animação 2D quadro a quadro.", 36, "play"),
        ),
    ),
    Group(
        "Projetos",
        (
            Program("cadcraft", "CADCraft", "Desenho técnico e plantas.", 97, "category"),
            Program(
                "craft-anything",
                "Craft Anything",
                "Estuda sites e programas e cria uma versão sua. Para criar, usa o Claude Code deste computador.",
                74,
                "search",
            ),
        ),
    ),
)
PROGRAMS = {program.key: program for group in GROUPS for program in group.programs}

# Creates images and video with AI, which needs an account and paid credits. Taskfy only opens its site.
ARTCRAFT_SITE = "https://getartcraft.com/"
MANUAL_SITE = "https://craft.wiki"
