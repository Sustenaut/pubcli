"""pubcli: one command-line behaviour for every pub* program (RULES.md)."""

from .codes import TABLE as CODES
from .failures import BadData, Bug, ConfigError, Denied, Exit, Failure, No, NoInput, Retry, Unavailable, UsageError
from .program import Command, Context, Program, env, today
from .redact import redact
from .select import select

__version__ = "0.1.0"

__all__ = [
                       "CODES",
                       "BadData",
                       "Bug",
                       "Command",
                       "ConfigError",
                       "Context",
                       "Denied",
                       "Exit",
                       "Failure",
                       "No",
                       "NoInput",
                       "Program",
                       "Retry",
                       "Unavailable",
                       "UsageError",
                       "__version__",
                       "env",
                       "redact",
                       "select",
                       "today",
]
