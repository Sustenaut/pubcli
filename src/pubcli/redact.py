"""The one redaction filter (RULES.md, CLI-05 and B4) every line pubcli prints to stderr
passes through: what `-vv` shows of integration calls, `-d`'s tracebacks, failure
messages and the issue link of a bug.

It removes the value of a URL query parameter that carries a credential
(`?token=`, `access_token`, `sig`, `signature`, `password`, `secret`, `key`),
whatever follows an `Authorization:` header, and the value of any environment
variable whose name says it is a secret (`*_TOKEN`, `*_SECRET`, `*_PASSWORD`,
`*_KEY`, `BWS_*`), wherever it appears. A program adds values of its own with
`add()` (`Context.secret()` does that for what it reads).
"""

from __future__ import annotations

import os
import re

MASK = "[redacted]"
SECRET_NAME = re.compile(r"(?:_TOKEN|_SECRET|_PASSWORD|_KEY)$|^BWS_|^GH_TOKEN$|^GITHUB_TOKEN$")
_QUERY = re.compile(r"(?i)([?&](?:access_token|token|sig|signature|password|secret|key|x-amz-signature)=)[^&#\s'\"]+")
_HEADER = re.compile(r"(?i)(authorization\s*[:=]\s*(?:(?:bearer|token|basic)\s+)?)[^\s'\",}]+")
_SHORTEST = 4  # a shorter value would hide ordinary words

_added: set[str] = set()


def add(value: str | None) -> None:
    """Hide this value too from now on."""
    if value and len(value) >= _SHORTEST:
        _added.add(value)


def secret_values(environ=None) -> list[str]:
    environ = os.environ if environ is None else environ
    found = {v for k, v in environ.items() if SECRET_NAME.search(k) and len(v) >= _SHORTEST}
    return sorted(found | _added, key=len, reverse=True)


def redact(text: str, environ=None) -> str:
    text = _QUERY.sub(lambda m: m.group(1) + MASK, text)
    text = _HEADER.sub(lambda m: m.group(1) + MASK, text)
    for value in secret_values(environ):
        text = text.replace(value, MASK)
    return text


_SECRET_OPTION = re.compile(r"(?i)^--?[\w-]*(token|secret|password|key)[\w-]*$")


def redact_argv(argv: list[str], environ=None) -> list[str]:
    """A command line with every value of an option whose name says secret masked,
    then the filter applied to each word."""
    out, mask_next = [], False
    for word in argv:
        if mask_next:
            out.append(MASK)
            mask_next = False
            continue
        if word.startswith("-") and "=" in word:
            name, _, _ = word.partition("=")
            if _SECRET_OPTION.match(name):
                out.append(f"{name}={MASK}")
                continue
        elif _SECRET_OPTION.match(word):
            mask_next = True
        out.append(redact(word, environ))
    return out
