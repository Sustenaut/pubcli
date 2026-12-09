"""What the user sees under a failure (RULES.md, CLI-04, B3): the hint hook.

Hints come from three sources, in this order:

1. the module's own (`Program(hints=...)`, and the `hint=` a failure was raised with);
2. the project's: the `cli` block of the nearest pubrules.json, `"messages"`;
3. the user's: `$XDG_CONFIG_HOME/pub/config.toml` (default `~/.config/pub/config.toml`),
   table `[messages]`.

A key is `CODE` (`"77"`) or `COMMAND/CODE` (`"deploy fulfil/77"`, the command's
words as typed after the program's name). The most specific key wins; between
keys alike, the later source wins. A hint is plain text: control characters are
removed, nothing in it is interpreted. A source that cannot be read gives no hints;
printing a failure never fails.
"""

from __future__ import annotations

import json
import os
import tomllib
import unicodedata
from pathlib import Path


def clean(text: str) -> str:
    """Plain text: every control character (newlines too) becomes a space."""
    return " ".join("".join(" " if unicodedata.category(ch).startswith("C") else ch for ch in text).split())


def project_config(start: Path | None = None) -> tuple[Path, dict] | None:
    """The nearest pubrules.json from `start` up, and what it holds, or None."""
    here = (start or Path.cwd()).resolve()
    for directory in (here, *here.parents):
        candidate = directory / "pubrules.json"
        if candidate.is_file():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            return (candidate, data) if isinstance(data, dict) else None
        if (directory / ".git").exists():
            return None
    return None


def user_config_path(environ=None) -> Path:
    environ = os.environ if environ is None else environ
    base = environ.get("XDG_CONFIG_HOME") or str(Path(environ.get("HOME", str(Path.home()))) / ".config")
    return Path(base) / "pub" / "config.toml"


def _messages(table) -> dict[str, str]:
    if not isinstance(table, dict):
        return {}
    return {str(k).strip(): v for k, v in table.items() if isinstance(v, str)}


def sources(module: dict | None, environ=None, start: Path | None = None) -> list[dict[str, str]]:
    found = [_messages({str(k): v for k, v in (module or {}).items()})]
    project = project_config(start)
    block = project[1].get("cli") if project else None
    found.append(_messages(block.get("messages") if isinstance(block, dict) else None))
    try:
        user = tomllib.loads(user_config_path(environ).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        user = {}
    found.append(_messages(user.get("messages")))
    return found


def choose(code: int, command: str, raised: str | None, module: dict | None,
           environ=None, start: Path | None = None) -> str | None:
    """The hint to print for a failure with `code` in `command` (words after the program's
    name, "" for none), given the hint it was raised with and the module's own."""
    layers = sources(module, environ, start)
    if raised:
        layers[0] = {**layers[0], f"{command}/{code}": raised}
    for key in (f"{command}/{code}", str(code)):
        for layer in reversed(layers):
            if key in layer and clean(layer[key]):
                return clean(layer[key])
    return None
