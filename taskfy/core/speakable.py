"""An answer written in Markdown, as it should be read aloud."""

from __future__ import annotations

import re

LONGEST = 1200  # About a minute and a half of speech.


def speakable(text: str, longest: int = LONGEST) -> str:
    text = re.sub(r"```.*?(```|\Z)", "\nO código está na tela.\n", text, flags=re.DOTALL)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", "o link na tela", text)
    if re.search(r"^\s*\|.*\|\s*$", text, re.MULTILINE):
        text = re.sub(r"(^\s*\|.*\|\s*$\n?)+", "A tabela está na tela.\n", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*(#{1,6}|[-*+]|>|\d+[.)])\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"[*`~]|(?<!\w)_|_(?!\w)", "", text)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    # A pause between lines that have no mark of their own.
    text = " ".join(line if line[-1] in ".,:;!?…" else f"{line}." for line in lines if re.search(r"\w", line))
    if len(text) <= longest:
        return text
    cut = text[:longest]
    end = max(cut.rfind(mark) for mark in (". ", "! ", "? "))
    return f"{cut[: end + 1] if end > 0 else cut.rsplit(' ', 1)[0]} O resto está na tela."
