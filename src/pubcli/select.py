"""Selecting named things (RULES.md, CLI-08).

    chosen = select(scenarios, patterns=args.scenario, list_files=args.scenarios,
                    names=lambda s: [s.cassette, f"{s.file}: {s.title}"], what="scenario")

A pattern is an exact name or a glob (`*`, `?`, `[...]`). It is matched against
each item's first name, and only when that matches nothing, against its other
names in turn. A list file holds one pattern a line; a line starting with `#` is
a comment (a `#` inside a name is not); `-` reads the list from stdin.

Nothing selected is never "all": a pattern that matches nothing, or a list that
names nothing, is a usage error (exit 2). Only when no selector was given at all,
and the command says so (`allow_all=True`), are all items chosen.
"""

from __future__ import annotations

import difflib
import sys
from collections.abc import Callable, Iterable, Sequence
from fnmatch import fnmatchcase
from pathlib import Path
from typing import TypeVar

from .failures import NoInput, UsageError

T = TypeVar("T")


def read_list(path: str) -> list[str]:
    """The patterns of a list file, or of stdin for `-`."""
    if path == "-":
        text = sys.stdin.read()
    else:
        try:
            text = Path(path).read_text(encoding="utf-8")
        except FileNotFoundError:
            raise NoInput(f"the list file {path} does not exist") from None
    return [line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")]


def _match(pattern: str, name: str) -> bool:
    return pattern == name or fnmatchcase(name, pattern)


def select(items: Iterable[T], *, patterns: Sequence[str] | None = (), list_files: Sequence[str] | None = (),
           names: Callable[[T], Sequence[str]] = lambda i: [str(i)], what: str = "item",
           allow_all: bool = False) -> list[T]:
    """The items the patterns and list files choose, in the items' own order, once each."""
    items = list(items)
    patterns, list_files = list(patterns or ()), list(list_files or ())
    if not patterns and not list_files:
        if allow_all:
            return items
        raise UsageError(f"name the {what}s to use", hint="give a name or a pattern, or a list file")
    for path in list_files:
        listed = read_list(path)
        if not listed:
            raise UsageError(f"the list {'on stdin' if path == '-' else path} names no {what}",
                             hint=f"an empty list selects nothing, never every {what}")
        patterns.extend(listed)
    chosen: set[int] = set()
    all_names = [list(names(i)) for i in items]
    for pattern in patterns:
        hit = set()
        for depth in range(max((len(n) for n in all_names), default=0)):
            hit = {k for k, n in enumerate(all_names) if len(n) > depth and _match(pattern, n[depth])}
            if hit:
                break
        if not hit:
            close = difflib.get_close_matches(pattern, [n[0] for n in all_names if n], n=1)
            raise UsageError(f"no {what} matches {pattern!r}",
                             hint=f"did you mean {close[0]!r}?" if close else None)
        chosen |= hit
    return [item for k, item in enumerate(items) if k in chosen]
