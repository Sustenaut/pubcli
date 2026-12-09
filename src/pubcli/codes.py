"""The exit codes every pub* program uses (RULES.md, CLI-03), and nothing else.

0, 1 and 2 are what GNU tools and every parser library already use; 65-78
are BSD sysexits.h's names for "could not produce a result"; 130 is the
shell's 128 + SIGINT.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Code:
    number: int
    name: str
    meaning: str


TABLE: tuple[Code, ...] = (
    Code(0, "ok", "done; the check passed"),
    Code(1, "no", "the answer is no: a check found problems, a need is not ready, the thing asked for failed"),
    Code(2, "usage", "bad command line: unknown command or option, bad value, empty selection"),
    Code(65, "data", "an input file is there but wrong (bad JSON, a schema error outside the configuration)"),
    Code(66, "no-input", "an input file or object named on the command line does not exist"),
    Code(69, "unavailable", "a service or integration could not be reached, or refused"),
    Code(70, "bug", "an unexpected error: the program's fault"),
    Code(75, "retry", "temporary: rate limit, lock busy, a 5xx answer; try again"),
    Code(77, "no-permission", "a token lacks a permission, or a prompt was needed with no terminal"),
    Code(78, "config", "pubrules.json, a block of it, or a required variable is missing or wrong"),
    Code(130, "interrupted", "stopped by Ctrl-C"),
)

BY_NUMBER: dict[int, Code] = {c.number: c for c in TABLE}
OK, NO, USAGE, DATA, NO_INPUT, UNAVAILABLE, BUG, RETRY, NO_PERMISSION, CONFIG, INTERRUPTED = (
    c.number for c in TABLE)

# A code of NO_RESULT or more means the program produced no result (B2).
NO_RESULT = 64


def name_of(number: int) -> str:
    return BY_NUMBER[number].name if number in BY_NUMBER else "unknown"
