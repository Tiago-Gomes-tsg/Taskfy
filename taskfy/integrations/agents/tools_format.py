"""How a tool is described to an agent, in the words of the Model Context Protocol."""

from __future__ import annotations

PART = 12_000  # Characters of a book, a notebook or a note given at a time.


def part(text: str, start: int) -> str:
    start = max(0, int(start))
    end = start + PART
    more = f"\n\n[Continua. Para a próxima parte, use inicio={end}.]" if len(text) > end else ""
    return (text[start:end] or "Não há mais texto.") + more


def tool(
    name: str,
    description: str,
    read_only: bool,
    required: tuple[str, ...] = (),
    destructive: bool = False,
    online: bool = False,
    **fields: dict,
) -> dict:
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": fields, "required": list(required)},
        "annotations": {"readOnlyHint": read_only, "destructiveHint": destructive, "openWorldHint": online},
    }


def text(description: str, *choices: str) -> dict:
    return {"type": "string", "description": description} | ({"enum": list(choices)} if choices else {})


def number(description: str) -> dict:
    return {"type": "integer", "description": description}


def flag(description: str) -> dict:
    return {"type": "boolean", "description": description}


def texts(description: str, limit: int = 50) -> dict:
    return {"type": "array", "maxItems": limit, "items": {"type": "string"}, "description": description}
