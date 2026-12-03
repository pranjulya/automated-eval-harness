"""Minimal ``.env`` loader (stdlib only).

Copying ``.env.example`` to ``.env`` should just work. Values already present in the process
environment always win, so an exported variable overrides the file. Nothing is logged or echoed.
"""

from __future__ import annotations

import os
import re
from collections.abc import MutableMapping
from pathlib import Path
from typing import Final

from .errors import ConfigError

__all__ = ["load_dotenv", "parse_dotenv"]

_KEY: Final = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def parse_dotenv(text: str) -> dict[str, str]:
    """Parse ``KEY=VALUE`` lines. Supports ``export``, quotes, and ``#`` comments."""

    values: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, separator, raw_value = line.partition("=")
        key = key.strip()
        if not separator or not _KEY.match(key):
            continue
        values[key] = _parse_value(raw_value.strip())
    return values


def _parse_value(raw: str) -> str:
    if raw[:1] in {'"', "'"}:
        quote = raw[0]
        end = raw.find(quote, 1)
        if end != -1:
            value = raw[1:end]
            return value.replace("\\n", "\n") if quote == '"' else value
    comment = re.search(r"\s#", raw)
    return (raw[: comment.start()] if comment else raw).strip()


def load_dotenv(
    path: Path | None = None, environ: MutableMapping[str, str] | None = None
) -> list[str]:
    """Load ``path`` (default ``./.env``) without overriding existing variables.

    Returns the names that were set. A missing file is not an error.
    """

    target = path if path is not None else Path.cwd() / ".env"
    env = environ if environ is not None else os.environ
    try:
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as error:
        raise ConfigError(
            ".env file cannot be read",
            details={"path": str(target), "reason": type(error).__name__},
        ) from error
    applied: list[str] = []
    for key, value in parse_dotenv(text).items():
        if key not in env:
            env[key] = value
            applied.append(key)
    return applied
