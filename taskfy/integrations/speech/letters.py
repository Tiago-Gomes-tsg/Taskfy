"""How a text in Brazilian Portuguese sounds. The phone has the same rules, in celular/src/voz/letras.js.

`sounds("Boa noite.")` gives `['b', "'o", 'A', ' ', 'n', "'o", 'j', 'tS', 'i', '.']`: one mark for each sound, `'` before the
strong vowel, `~` after what comes out through the nose, and the pauses. The marks are the ones of robot.json.
"""

from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = json.loads((Path(__file__).parents[2] / "resources" / "voice" / "robot.json").read_text(encoding="utf-8"))
VOWELS = "aeiouáéíóúâêôãõũàü"
PLAIN = dict(zip("áéíóúâêôãõũàü", "aeiouaeoaouau", strict=True))
STRONG = "áéíóúâêô"
WEAK = frozenset(DATA["weak"])
STOPS = frozenset("pbtdkg")
VOICED = frozenset(["b", "d", "g", "v", "z", "Z", "m", "n", "l", "r", "R", "J", "L", "dZ"])

# Numbers

UNITS = ["zero", "um", "dois", "três", "quatro", "cinco", "seis", "sete", "oito", "nove", "dez", "onze", "doze", "treze", "quatorze", "quinze", "dezesseis", "dezessete", "dezoito", "dezenove"]
TENS = ["vinte", "trinta", "quarenta", "cinquenta", "sessenta", "setenta", "oitenta", "noventa"]
HUNDREDS = ["cento", "duzentos", "trezentos", "quatrocentos", "quinhentos", "seiscentos", "setecentos", "oitocentos", "novecentos"]
SCALES = (("", ""), ("mil", "mil"), ("milhão", "milhões"), ("bilhão", "bilhões"), ("trilhão", "trilhões"))
MONTHS = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
ORDINALS = ["primeiro", "segundo", "terceiro", "quarto", "quinto", "sexto", "sétimo", "oitavo", "nono", "décimo"]
SIGNS = {
    "%": " por cento", "°c": " graus", "º": "", "ª": "", "°": " graus", "&": " e ", "+": " mais ", "=": " igual a ", "@": " arroba ", "#": " ", "/": " ", "$": " ",
}  # fmt: skip
UNIT_NAMES = {
    "km/h": "quilômetros por hora", "km": "quilômetros", "kg": "quilos", "cm": "centímetros", "mm": "milímetros", "m": "metros", "g": "gramas", "min": "minutos",
    "gb": "gigabáites", "mb": "megabáites", "kb": "quilobáites", "tb": "terabáites", "h": "horas", "s": "segundos", "ms": "milissegundos", "x": "vezes",
}  # fmt: skip
SPELLED = dict(
    zip(
        "abcdefghijklmnopqrstuvwxyz",
        ["á", "bê", "cê", "dê", "é", "éfi", "gê", "agá", "í", "jóta", "cá", "éli", "êmi", "êni", "ó", "pê", "quê", "érri", "éssi", "tê", "u", "vê", "dábliu", "xis", "ípsilon", "zê"],
        strict=True,
    )
)


def _hundreds(number: int, she: bool) -> str:
    if number == 100:
        return "cem"
    parts = []
    if number >= 100:
        word = HUNDREDS[number // 100 - 1]
        parts.append(word.replace("os", "as") if she and number >= 200 else word)
        number %= 100
    if number >= 20:
        parts.append(TENS[number // 10 - 2])
        number %= 10
    if number or not parts:
        word = UNITS[number]
        parts.append({"um": "uma", "dois": "duas"}.get(word, word) if she else word)
    return " e ".join(parts)


def number(digits: str, she: bool = False) -> str:
    """A whole number in words. A very long one, or one that starts with zero, is read digit by digit."""
    if len(digits) > 15 or (len(digits) > 1 and digits[0] == "0"):
        return " ".join(UNITS[int(digit)] for digit in digits)
    value, parts = int(digits), []
    if value < 1000:
        return _hundreds(value, she)
    for scale in range(4, -1, -1):
        part = value // 1000**scale % 1000
        if not part:
            continue
        name = SCALES[scale][part > 1]
        words = name if scale == 1 and part == 1 else f"{_hundreds(part, she and scale < 2)} {name}".strip()
        parts.append((words, part))
    text = parts[0][0]
    for words, part in parts[1:]:
        last = words == parts[-1][0]
        text += (" e " if last and (part < 101 or part % 100 == 0) else " ") + words
    return text


def _she(rest: str) -> bool:
    """Whether what is counted is feminine: duas tarefas, dois dias."""
    word = re.match(r"\s+([a-zà-ü]+)", rest)
    return bool(word) and bool(re.search(r"(a|as|ções|ção|dades|vezes)$", word[1])) and not re.match(r"(dias?|mapas?|temas?|programas?|sistemas?|problemas?|para|da|na|a|as)$", word[1])


def _amount(match: re.Match) -> str:
    whole, part = match[1].replace(".", ""), match[2]
    unit = UNIT_NAMES.get(match[3] or "", match[3] or "")
    text = number(whole, _she(f" {unit}") if unit else _she(match.string[match.end() :]))
    if part:
        text += f" vírgula {number(part)}"
    if whole == "1" and not part:
        unit = "vez" if unit == "vezes" else unit.replace("s por", " por").removesuffix("s")
    return f" {text} {unit} "


def _money(match: re.Match) -> str:
    whole, cents = match[1].replace(".", ""), match[2]
    text = f"{number(whole)} {'real' if whole == '1' else 'reais'}"
    return f" {text} e {number(cents.lstrip('0') or '0')} centavos " if cents and int(cents) else f" {text} "


def _hour(match: re.Match) -> str:
    hour, minute = int(match[1]), int(match[2] or 0)
    text = f"{number(str(hour), True)} {'hora' if hour == 1 else 'horas'}"
    return f" {text} e {number(str(minute))} " if minute else f" {text} "


def _date(match: re.Match) -> str:
    day, month = int(match[1]), int(match[2])
    if not (1 <= day <= 31 and 1 <= month <= 12):
        return f" {number(str(day))} {number(str(month))} "
    year = f" de {number(match[3])}" if match[3] else ""
    return f" {'primeiro' if day == 1 else number(str(day))} de {MONTHS[month - 1]}{year} "


def _ordinal(match: re.Match) -> str:
    value = int(match[1])
    word = ORDINALS[value - 1] if 1 <= value <= 10 else number(match[1])
    return re.sub("o$", "a", word) if match[2] == "ª" and value <= 10 else word


def _capitals(match: re.Match) -> str:
    """PC, IA and GPT are read letter by letter. TASKFY in capitals is a word."""
    word = match[0].lower()
    if word in DATA["said_as"] or word in WEAK or word in UNIT_NAMES:
        return match[0]
    if len(word) <= 2 or not re.search("[aeiou]", word):
        return "-".join(SPELLED[letter] for letter in word)
    return match[0]


def in_words(text: str) -> str:
    """Only letters and pauses remain."""
    text = unicodedata.normalize("NFC", text)
    text = re.sub(r"\b[A-Z]{2,5}\b", _capitals, text) if text != text.upper() else text
    text = text.lower().replace("wi-fi", "wifi").replace("e-mail", "email")
    text = re.sub(r"r\$\s*(\d+(?:\.\d{3})*)(?:,(\d{1,2}))?", _money, text)
    text = re.sub(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\b", _date, text)
    text = re.sub(r"\b(\d{1,2})(?::(\d{2})(?::\d{2})?|h(\d{2})?)\b", lambda m: _hour(m) if m[2] else _hour(re.match(r"(\d+)h?(\d*)", m[0])), text)
    text = re.sub(r"\b(\d{1,4})([ºª])", _ordinal, text)
    text = re.sub(r"(?<![\w])-(?=\d)", " menos ", text)
    names = "|".join(sorted(UNIT_NAMES, key=len, reverse=True))
    text = re.sub(rf"(\d+(?:\.\d{{3}})*)(?:[,.](\d+))?(?:\s?({names})\b)?", _amount, text)
    for sign, words in SIGNS.items():
        text = text.replace(sign, words)
    text = re.sub(r"\s[-–—]\s|[():–—\n]", ", ", text)
    text = text.replace("…", ".")
    return re.sub(r"[^a-zà-üç.,;!?]+", " ", text)


# Words


def _nuclei(word: str) -> list[tuple[int, int]]:
    """Where each syllable has its vowel, and how many letters the vowel takes with the glide after it."""
    found, at = [], 0
    while at < len(word):
        letter, following, rest = word[at], word[at + 1 : at + 2], word[at + 2 :]
        if letter not in VOWELS:
            at += 1
            continue
        if letter == "u" and at and word[at - 1] in "qg" and following and following in VOWELS:
            at += 1  # Silent, or a glide before the vowel.
            continue
        size = 1
        if letter + following in ("ão", "ãe", "õe") or (letter + following == "ao" and rest in ("", "s")):
            size = 2
        elif following and following in "iu" and letter not in "íú" and PLAIN.get(letter, letter) != following:
            apart = (
                rest.startswith("nh")
                or re.match(r"[mnrlz]($|[^aeiouáéíóúâêôãõh])", rest)
                or rest in ("u", "us", "ram")
                or (letter == "i" and following == "u" and rest not in ("", "s"))
            )
            size = 1 if apart else 2
        found.append((at, size))
        at += size
    return found


def _strong(word: str, nuclei: list[tuple[int, int]]) -> int:
    for index, (at, _size) in enumerate(nuclei):
        if word[at] in STRONG:
            return index
    last = len(nuclei) - 1
    for index, (at, _size) in enumerate(nuclei):
        if word[at] in "ãõ" and index == last:
            return index
    glide = nuclei[last][1] == 2
    if last and not glide and re.search(r"([aeo]s?|am|em|ens)$", word):
        return last - 1
    return last


def _quality(word: str, at: int) -> str:
    """Whether a strong `e` or `o` without a mark is open. The spelling does not tell, so these are the usual endings."""
    if known := DATA["quality"].get(word):
        return known
    letter, end = word[at], word[at:]
    return letter.upper() if end in DATA["open"][letter] else letter


@lru_cache(maxsize=4096)
def word_sounds(word: str) -> tuple[str, ...]:
    word = DATA["said_as"].get(word, word)
    nuclei = _nuclei(word)
    if not nuclei:
        return tuple(sound for letter in word if letter in SPELLED for sound in (*word_sounds(SPELLED[letter]),))
    strong = -1 if word in WEAK else _strong(word, nuclei)
    starts = {at: (index, size) for index, (at, size) in enumerate(nuclei)}
    out: list[str] = []
    at = 0
    while at < len(word):
        letter, following = word[at], word[at + 1 : at + 2]
        soft = bool(following) and following in "eiéíêy"
        if at in starts:
            index, size = starts[at]
            at += _vowel(word, at, size, index == strong, index == len(nuclei) - 1, out)
            continue
        step = 1
        double = letter == following and letter not in "rs"
        if double and not (letter == "c" and word[at + 2 : at + 3] and word[at + 2] in "eiéíê"):
            at += 1
            continue
        if letter == "u":  # After q or g.
            if word[at - 1] == "g" and following in "aoáóâôã" or word[at - 1] == "q" and following in "aoáóâôã" or any(part in word for part in DATA["loud_u"]):
                out.append("w")
        elif letter == "c":
            if following == "h":
                out.append("S")
                step = 2
            elif soft:
                out.append("s")
            elif following == "k":
                pass
            else:
                out.append("k")
        elif letter == "ç":
            out.append("s")
        elif letter == "g":
            out.append("Z" if soft else "g")
        elif letter == "j":
            out.append("Z")
        elif letter == "q" or letter == "k":
            out.append("k")
        elif letter == "h":
            pass
        elif letter in "nl" and following == "h":
            out.append("J" if letter == "n" else "L")
            step = 2
        elif letter == "l":
            after = word[at + 1 : at + 2]
            out.append("l" if after and after in VOWELS + "y" else "w")
        elif letter == "r":
            if following == "r":
                out.append("R")
                step = 2
            else:
                out.append("R" if at == 0 or word[at - 1] in "nls" else "r")
        elif letter == "s":
            if following == "h":
                out.append("S")
                step = 2
            elif following == "s" or (following == "c" and word[at + 2 : at + 3] and word[at + 2] in "eiéíê") or following == "ç":
                out.append("s")
                step = 2
            else:
                between = at and word[at - 1] in VOWELS and following and following in VOWELS
                out.append("z" if between else "s")
        elif letter == "z":
            out.append("s" if at == len(word) - 1 else "z")
        elif letter == "x":
            if at == len(word) - 1:
                out += ["k", "s"]
            elif following == "c" and word[at + 2 : at + 3] and word[at + 2] in "eiéíê":
                out.append("s")
                step = 2
            elif following not in VOWELS:
                out.append("s")
            else:
                out.append("z" if re.match(r"(in|co)?e$", word[:at]) else "S")
        elif letter == "p" and following == "h":
            out.append("f")
            step = 2
        elif letter == "t" and following == "h":
            out.append("t")
            step = 2
        elif letter == "w":
            out.append("w")
        elif letter == "y":
            out.append("j" if following and following in VOWELS else "i")
        elif letter in "bdfmnptv":
            out.append(letter)
        at += step
    return tuple(_settle(out))


def _vowel(word: str, at: int, size: int, strong: bool, last: bool, out: list[str]) -> int:
    """Add a vowel, with its glide and the nose of the `m` or `n` after it. Returns how many letters it took."""
    letter, rest = word[at], word[at + size :]
    plain = PLAIN.get(letter, letter)
    mark = "'" if strong else ""
    if size == 2:
        glide = "w" if word[at + 1] in "uo" else "j"
        if letter in "ãõũ":
            out += [f"{mark}{plain}~", f"{glide}~"]
        else:
            out += [f"{mark}{letter.upper().translate(str.maketrans('ÉÓ', 'EO')) if letter in 'éó' else plain}", glide]
        return size
    closed = re.match(r"[mn]($|[^aeiouáéíóúâêôãõũàhmn])", rest)
    if letter in "ãõ" or closed:
        out.append(f"{mark}{plain}~")
        if not closed:
            return 1
        ending = rest[1:]
        if ending in ("", "s") and plain == "e":
            out.append("j~")
        elif ending == "" and plain == "a" and not strong:
            out.append("w~")
        elif ending and ending[0] in "pbtdkgcqç" and not (ending[0] in "cç" and (ending[0] == "ç" or ending[1:2] in tuple("eiéíê"))):
            out.append("m" if ending[0] in "pb" else "n" if ending[0] in "td" else "N")
        return 2
    final = last and rest in ("", "s")
    if letter in "éó":
        sound = PLAIN[letter].upper()
    elif letter in "êôíúü":
        sound = plain
    elif plain == "a":
        sound = "A" if letter == "â" or (not strong and final) or (strong and rest[:1] and rest[:1] in "mn" and letter == "a") else "a"
    elif strong and letter in "eo":
        sound = letter if rest[:1] and rest[:1] in "mn" and word not in DATA["quality"] else _quality(word, at)
    elif not strong and final and letter in "eo":
        sound = "i" if letter == "e" else "u"
    elif not strong and at == 0 and letter == "e" and re.match(r"(s|x)[^aeiouáéíóúâêôãõ]", rest):
        sound = "i"
    else:
        sound = plain
    out.append(mark + sound)
    return 1


def _is_vowel(sound: str) -> bool:
    return sound.lstrip("'") in DATA["vowels"]


def _settle(sounds: list[str]) -> list[str]:
    """What neighbours change: a small `i` where a stop has no vowel, `t` and `d` before `i`, and `s` that gets a voice."""
    out: list[str] = []
    if len(sounds) > 1 and sounds[0] == "s" and sounds[1] in STOPS | {"m", "n", "f", "l"}:
        out.append("I")
    for index, sound in enumerate(sounds):
        after = sounds[index + 1] if index + 1 < len(sounds) else ""
        if sound == "s" and after in VOICED:
            sound = "z"
        if sound == "i" and out[-1:] == ["i"]:
            continue  # Séries.
        out.append(sound)
        if (sound in STOPS or sound in ("f", "v")) and not _is_vowel(after) and after not in ("l", "r"):
            out.append("I")
    for index, sound in enumerate(out[:-1]):
        if sound in "td" and out[index + 1].lstrip("'") in ("i", "I", "i~", "j"):
            out[index] = "tS" if sound == "t" else "dZ"
    return out


def sounds(text: str) -> list[str]:
    """The whole text. A space comes before each word that is not leaning on the next one."""
    out: list[str] = []
    for piece in re.findall(r"[a-zà-üç]+|[.,;!?]", in_words(text)):
        if piece in DATA["pauses"]:
            if out and out[-1] not in DATA["pauses"]:
                out.append(piece)
        elif found := word_sounds(piece):
            if out and out[-1] not in DATA["pauses"]:
                out.append(" ")
            out += found
    if out and out[-1] not in DATA["pauses"]:
        out.append(".")
    return out
