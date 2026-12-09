"""What a command raises when it ends without success (RULES.md, CLI-03, CLI-04).

A module picks a *kind* of failure, never a number: each class carries its
code from the table in codes.py. `Failure` itself cannot be raised, so no
module can invent a code.

    raise ConfigError("pubrules.json has no deploy block", hint="add one with `pub rules sync`")

`Exit` ends a command that has already written its result: 0 or 1 only.
"""

from __future__ import annotations

from . import codes


class Failure(Exception):
    """A failure of one kind. Raise a subclass; `Failure` alone is refused."""

    code: int = -1

    def __init__(self, message: str, *, hint: str | None = None):
        if type(self) is Failure or self.code not in codes.BY_NUMBER or self.code in (codes.OK, codes.INTERRUPTED):
            raise TypeError("raise a kind of failure (pubcli.ConfigError, pubcli.No, ...), not Failure itself")
        super().__init__(message)
        self.message = message
        self.hint = hint

    @property
    def name(self) -> str:
        return codes.name_of(self.code)


class No(Failure):
    """The answer is no: a check found problems, or what was asked failed."""
    code = codes.NO


class UsageError(Failure):
    """The command line is wrong: a bad value, or a selection that names nothing."""
    code = codes.USAGE


class BadData(Failure):
    """An input file is there but wrong."""
    code = codes.DATA


class NoInput(Failure):
    """A file or object named on the command line does not exist."""
    code = codes.NO_INPUT


class Unavailable(Failure):
    """A service or integration could not be reached, or refused."""
    code = codes.UNAVAILABLE


class Bug(Failure):
    """Something the program did not expect: its own fault."""
    code = codes.BUG


class Retry(Failure):
    """Temporary: try again later."""
    code = codes.RETRY


class Denied(Failure):
    """A token lacks a permission, or a prompt was needed with no terminal."""
    code = codes.NO_PERMISSION


class ConfigError(Failure):
    """Configuration (pubrules.json, a block, a required variable) is missing or wrong."""
    code = codes.CONFIG


class Exit(Exception):
    """End a command that has written its result, with 0 (yes) or 1 (no)."""

    def __init__(self, code: int):
        if code not in (codes.OK, codes.NO):
            raise TypeError("Exit takes 0 or 1; raise a kind of failure for anything else")
        super().__init__(code)
        self.code = code


KINDS: dict[int, type[Failure]] = {k.code: k for k in (No, UsageError, BadData, NoInput, Unavailable, Bug,
                                                         Retry, Denied, ConfigError)}
