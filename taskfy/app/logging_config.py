from __future__ import annotations

import logging
import re
import sys
from logging.handlers import RotatingFileHandler

from taskfy.app.config import AppConfig

SECRET_PATTERNS = [
    re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"),
    re.compile(r"(ya29\.[0-9A-Za-z_\-\.]+)"),
    re.compile(r"((?:api[_-]?key|token|secret)\s*[=:]\s*)([^\s]+)", re.IGNORECASE),
]


def one_line(text: str) -> str:
    """Another device writes part of some lines. It must not be able to write a whole line, or a false error."""
    return " ⏎ ".join(text.splitlines()) if text else text


class Formatter(logging.Formatter):
    def formatException(self, ei) -> str:  # noqa: N802
        """The words of an error may come from outside. Only the last lines are its words, and they are kept apart."""
        text = super().formatException(ei)
        words = str(ei[1])
        return text.replace(words, one_line(words)) if "\n" in words else text


class SecretMaskingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        for pattern in SECRET_PATTERNS:
            if pattern.groups >= 2:
                message = pattern.sub(r"\1***", message)
            else:
                message = pattern.sub("***", message)
        record.msg = one_line(message)
        record.args = ()
        return True


def log_unhandled(exc_type, exc, traceback) -> None:
    """Errors inside Qt slots only reach this hook; the packaged app has no console to show them."""
    if not issubclass(exc_type, KeyboardInterrupt):
        logging.getLogger("taskfy").error("Erro inesperado", exc_info=(exc_type, exc, traceback))
    sys.__excepthook__(exc_type, exc, traceback)


def configure_logging(config: AppConfig) -> None:
    config.logs_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, config.log_level.upper(), logging.INFO)
    formatter = Formatter("%(asctime)s %(levelname)s [%(name)s] %(message)s")

    file_handler = RotatingFileHandler(
        config.logs_dir / "taskfy.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler.addFilter(SecretMaskingFilter())

    handlers: list[logging.Handler] = [file_handler]
    if sys.stderr:  # None in the windowed executable
        console_handler = logging.StreamHandler()
        console_handler.setFormatter(formatter)
        console_handler.addFilter(SecretMaskingFilter())
        handlers.append(console_handler)

    logging.basicConfig(level=level, handlers=handlers, force=True)
