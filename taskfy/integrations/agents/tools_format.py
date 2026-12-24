"""How a tool is described to an agent, in the words of the Model Context Protocol."""

from __future__ import annotations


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
