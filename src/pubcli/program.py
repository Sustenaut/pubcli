"""The program every pub* Python module builds its command line from (RULES.md).

    from pubcli import Program, ConfigError

    program = Program("pubdemo", __version__, summary="Show how a pub* program behaves.",
                      examples=["pubdemo greet --name Ada"], issues="https://github.com/o/pubdemo/issues")

    @program.command("greet", help="Say hello.", examples=["pubdemo greet --name Ada"])
    def greet(ctx):
        ctx.print(f"hello {ctx.args.name}")

    greet.option("--name", metavar="NAME", required=True, help="Who to greet.")

    def main():
        raise SystemExit(program.run())

The program owns argparse (no abbreviations, suggestions on typos, `--x VAL` and
`--x=VAL`), the common options (`-q`, `-v`, `-d`, `--no-input`, `--no-color`,
`-V/--version`, `-h/--help`, `--describe`), the exit codes, printing a failure once,
last, with its hint, Ctrl-C, and the redaction of everything written to stderr.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import getpass
import json
import os
import re
import signal
import sys
import traceback
import urllib.parse
from collections.abc import Callable
from typing import Any

from . import codes, hints, redact
from .failures import ConfigError, Denied, Exit, Failure, No, UsageError

# The short flags a program may define, each with the one long flag it pairs with (CLI-06).
RESERVED_SHORT = {"-h": "--help", "-q": "--quiet", "-v": "--verbose", "-V": "--version", "-d": "--debug",
                  "-n": "--dry-run", "-y": "--yes", "-o": "--output"}
# Reserved with no meaning yet (B5): no program may take them.
HELD_SHORT = ("-f", "-a")
KEBAB = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
WRITES = ("local", "remote", "severe")
# Who a command is for (CLI-02): a person, an LLM, or only a machine (CI, a service, another program).
AUDIENCES = ("person", "llm", "machine")
LEVELS = {"quiet": 0, "normal": 1, "verbose": 2, "debug": 4}
COMMON_VARIABLES = {
    "PUB_VERBOSITY": "quiet, normal, verbose or debug; -q, -v and -d win over it",
    "NO_COLOR": "no colour when set",
    "FORCE_COLOR": "colour even when stdout is not a terminal",
}
CLEANUP_SECONDS = 10


class _ParseError(Exception):
    def __init__(self, message: str, parser: argparse.ArgumentParser):
        super().__init__(message)
        self.message = message
        self.parser = parser


class _Parser(argparse.ArgumentParser):
    """argparse, raising instead of exiting on a bad command line, so the program
    prints it as every other failure."""

    def error(self, message):
        raise _ParseError(message, self)


class _Describe(argparse.Action):
    def __init__(self, option_strings, dest, program=None, **kw):
        super().__init__(option_strings, dest, nargs=0, **kw)
        self.program = program

    def __call__(self, parser, namespace, values, option_string=None):
        sys.stdout.write(json.dumps(self.program.describe(), indent=2) + "\n")
        sys.stdout.flush()
        parser.exit(0)


def _check_flags(flags: tuple[str, ...]) -> None:
    """A program's own option breaks no flag rule (CLI-06); a mistake here is the module's,
    found when the module loads, never by a user."""
    longs = [f for f in flags if f.startswith("--")]
    shorts = [f for f in flags if f.startswith("-") and not f.startswith("--")]
    if not longs:
        raise ValueError(f"option {flags!r} has no long --kebab-case form")
    for f in longs:
        if not KEBAB.match(f[2:]):
            raise ValueError(f"option {f} is not --kebab-case")
    for f in shorts:
        if f in HELD_SHORT:
            raise ValueError(f"short flag {f} is reserved with no meaning yet")
        if f not in RESERVED_SHORT:
            raise ValueError(f"short flag {f} is not one of {', '.join(RESERVED_SHORT)}")
        if RESERVED_SHORT[f] not in longs:
            raise ValueError(f"short flag {f} means {RESERVED_SHORT[f]} only")


def _check_audience(what: str, audience: tuple[str, ...]) -> None:
    for who in audience:
        if who not in AUDIENCES:
            raise ValueError(f"{what} is for {who!r}, not one of {', '.join(AUDIENCES)}")
    if "machine" in audience and len(audience) > 1:
        raise ValueError(f"{what} is for a machine only, or for a person or an LLM, not both")


def _record(flags, kw) -> dict:
    action = kw.get("action", "store")
    takes = action in ("store", "append", "extend") and kw.get("nargs") != 0
    return {"flags": list(flags), "metavar": kw.get("metavar") if takes else None, "takes_value": takes,
            "repeatable": action in ("append", "extend", "count"), "required": bool(kw.get("required")),
            "help": kw.get("help", "")}


class _Options:
    """What adds options to a parser and records them for --describe."""

    def __init__(self, target, record: list):
        self._target = target
        self._record = record

    def option(self, *flags: str, **kw):
        _check_flags(flags)
        if kw.get("action") in ("store", "append", None) and "metavar" not in kw and kw.get("nargs") != 0:
            raise ValueError(f"option {flags[-1]} takes a value: give its metavar (FILE, NAME, URL, ...)")
        self._target.add_argument(*flags, **kw)
        self._record.append(_record(flags, kw))
        return self


class Command(_Options):
    def __init__(self, program: Program, path: str, parser: argparse.ArgumentParser, help: str,
                 writes: str | None, examples: list[str], variables: dict[str, str], confirm: str | None,
                 audience: tuple[str, ...] = ()):
        self.audience = audience
        self.options: list[dict] = []
        super().__init__(parser, self.options)
        self.program, self.path, self.parser, self.help = program, path, parser, help
        self.writes, self.examples, self.variables, self.confirm_what = writes, examples, variables, confirm
        self.operands: list[dict] = []
        self.handler: Callable | None = None
        self.has_json = False

    def __call__(self, fn: Callable) -> Command:
        self.handler = fn
        self.parser.set_defaults(_handler=fn)
        return self

    def operand(self, name: str, *, metavar: str | None = None, help: str = "", optional: bool = False,
                many: bool = False) -> Command:
        """A positional operand: only for the command's main object (CLI-06)."""
        nargs = ("*" if optional else "+") if many else ("?" if optional else None)
        self.parser.add_argument(name, metavar=metavar or name.upper(), help=help, nargs=nargs)
        self.operands.append({"name": name, "metavar": metavar or name.upper(), "optional": optional,
                              "repeatable": many, "help": help})
        return self

    def exclusive(self, *, required: bool = False) -> _Options:
        """A group of options of which at most one (exactly one, when required) is given."""
        return _Options(self.parser.add_mutually_exclusive_group(required=required), self.options)

    def json(self) -> Command:
        """`--json`: the result as one JSON document on stdout, and a failure also as JSON on stderr."""
        self.has_json = True
        return self.option("--json", action="store_true", help="print the result as JSON")

    def plain(self) -> Command:
        """`--plain`: one record a line, for grep and awk, where a table is printed."""
        return self.option("--plain", action="store_true", help="one record a line, no table")

    def output(self) -> Command:
        """`-o/--output FILE`: write the result to FILE (`-`, the default, is stdout)."""
        return self.option("-o", "--output", metavar="FILE", default="-", help="write the result to FILE")


def _common(parser: argparse.ArgumentParser, program: Program, top: bool, record: list | None) -> None:
    """The common options, on the program and on every command, so they work before or after
    the command's name. On a command they default to nothing, so the program's stand.
    argparse parses a command's options into a namespace of its own, so `-v` before the
    command and `-v` after it count once each, not together: `-v talk -v` is -v, not -vv."""
    kw = {} if top else {"default": argparse.SUPPRESS}
    spec = [
        (("-h", "--help"), {"action": "help", "default": argparse.SUPPRESS, "help": "show this help and exit"}),
        (("-q", "--quiet"), {"action": "store_true", "help": "print errors only", **kw}),
        (("-v", "--verbose"), {"action": "count", "help": "say more; -vv adds the calls made through integrations",
                               **({"default": 0} if top else kw)}),
        (("-d", "--debug"), {"action": "store_true", "help": "print everything, tracebacks too", **kw}),
        (("--no-input",), {"action": "store_true", "help": "never prompt; fail where a prompt was needed", **kw}),
        (("--no-color",), {"action": "store_true", "help": "no colour", **kw}),
    ]
    if top:
        spec += [
            (("-V", "--version"), {"action": "version", "version": f"{program.name} {program.version}",
                                   "help": "print the version and exit"}),
            (("--describe",), {"action": _Describe, "program": program,
                               "help": "print the program's commands and options as JSON and exit"}),
        ]
    for flags, options in spec:
        parser.add_argument(*flags, **options)
        if record is not None:
            options = {k: v for k, v in options.items() if k != "program"}
            if options.get("action") in ("help", "version", _Describe):
                options["action"] = "store_true"
            record.append(_record(flags, options))


class _Formatter(argparse.RawDescriptionHelpFormatter):
    pass


def _text(summary: str, examples: list[str]) -> str:
    if not examples:
        return summary
    return summary + "\n\nexamples:\n" + "\n".join(f"  {e}" for e in examples)


class Program:
    def __init__(self, name: str, version: str, *, summary: str, examples: list[str] | tuple = (),
                 hints: dict[str | int, str] | None = None, variables: dict[str, str] | None = None,
                 docs: str | None = None, issues: str | None = None):
        if not KEBAB.match(name):
            raise ValueError(f"program name {name!r} is not kebab-case")
        self.name, self.version, self.summary = name, version, summary
        self.examples, self.hints = list(examples), {str(k): v for k, v in (hints or {}).items()}
        self.variables = {**(variables or {}), **COMMON_VARIABLES}
        self.docs, self.issues = docs, issues
        self.common_options: list[dict] = []
        self.parser = _Parser(prog=name, add_help=False, allow_abbrev=False, formatter_class=_Formatter,
                              description=_text(summary, self.examples), epilog=self._epilog(self.variables))
        _common(self.parser, self, True, self.common_options)
        self._groups: dict[str, tuple[argparse.ArgumentParser, Any, str]] = {}
        self._subparsers = self.parser.add_subparsers(dest="_command", metavar="COMMAND", title="commands",
                                                      required=True, parser_class=_Parser)
        self.commands: dict[str, Command] = {}

    def _epilog(self, variables: dict[str, str]) -> str:
        lines = []
        if variables:
            lines += ["environment:"] + [f"  {k:<16} {v}" for k, v in variables.items()]
        if self.docs:
            lines.append(f"docs: {self.docs}")
        if self.issues:
            lines.append(f"issues: {self.issues}")
        return "\n".join(lines)

    def _subparsers_of(self, words: list[str]):
        if not words:
            return self._subparsers
        key = " ".join(words)
        if key not in self._groups:
            raise ValueError(f"declare the group {key!r} with program.group() first")
        return self._groups[key][1]

    def _parser(self, words: list[str], help: str, description: str, epilog: str, *, listed: bool = True):
        sub = self._subparsers_of(words[:-1])
        # argparse lists a command in its parent's help only when it is given `help`.
        shown = {"help": help} if listed else {}
        parser = sub.add_parser(words[-1], **shown, add_help=False, allow_abbrev=False,
                                formatter_class=_Formatter, description=description, epilog=epilog,
                                prog=f"{self.name} {' '.join(words)}")
        _common(parser, self, False, None)
        return parser

    def group(self, path: str, *, help: str) -> None:
        """A noun that holds commands: `program.group("signing-key", ...)`, then
        `program.command("signing-key backup", ...)` (noun then verb, CLI-01). It is for
        whoever its commands are for."""
        words = path.split()
        if not all(KEBAB.match(w) for w in words):
            raise ValueError(f"group {path!r} is not kebab-case")
        parser = self._parser(words, help, help, "")
        sub = parser.add_subparsers(dest=f"_command_{len(words)}", metavar="COMMAND", title="commands",
                                    required=True, parser_class=_Parser)
        self._groups[path] = (parser, sub, help)

    def command(self, path: str, *, help: str, writes: str | None = None, examples: list[str] | tuple = (),
                variables: dict[str, str] | None = None, confirm: str | None = None,
                audience: tuple[str, ...] | list[str] = ()) -> Command:
        """A command. `writes` is None for a command that only reads; "local" for one that
        writes files it owns (gets `--check`); "remote" for one that changes remote state
        (gets `-n/--dry-run` and `-y/--yes`); "severe" for an irreversible one (gets
        `-n/--dry-run` and `--confirm=NAME`, where `confirm` is NAME's metavar).
        `audience` says who it is for: "person", "llm" or both, or "machine" alone, which
        leaves it out of the help and not out of `--describe`."""
        words = path.split()
        if not words or not all(KEBAB.match(w) for w in words):
            raise ValueError(f"command {path!r} is not kebab-case")
        if writes not in (None, *WRITES):
            raise ValueError(f"writes is one of None, {', '.join(WRITES)}")
        if (writes == "severe") != bool(confirm):
            raise ValueError("a severe command, and only one, names what --confirm takes")
        audience = tuple(audience)
        _check_audience(f"command {path!r}", audience)
        variables = dict(variables or {})
        parser = self._parser(words, help, _text(help, list(examples)), self._epilog(variables),
                              listed="machine" not in audience)
        cmd = Command(self, path, parser, help, writes, list(examples), variables, confirm, audience)
        if writes == "local":
            cmd.option("--check", action="store_true", help="change nothing; exit 1 if something would change")
        elif writes in ("remote", "severe"):
            cmd.option("-n", "--dry-run", action="store_true", help="show what would change, and change nothing")
            if writes == "remote":
                cmd.option("-y", "--yes", action="store_true", help="go ahead without asking")
            else:
                cmd.option("--confirm", metavar=confirm, help=f"go ahead: the {confirm} this changes, typed out")
        parser.set_defaults(_path=path)
        self.commands[path] = cmd
        return cmd

    def _held(self, group: str) -> list[str]:
        """Whoever the commands of `group` are for."""
        held = {w for p, c in self.commands.items() if p.startswith(group + " ") for w in c.audience}
        return [w for w in AUDIENCES if w in held]

    def _unlist_machine_groups(self) -> None:
        """Leave each group that holds only machine commands out of the help. Known once
        every command is declared; argparse keeps what the help lists in _choices_actions."""
        for path in self._groups:
            if self._held(path) == ["machine"]:
                *parent, word = path.split()
                listed = self._subparsers_of(parent)._choices_actions
                listed[:] = [a for a in listed if a.dest != word]

    # --describe (B6)
    def describe(self) -> dict:
        def tree(prefix: list[str]) -> list[dict]:
            out = []
            depth = len(prefix)
            keys = sorted({p.split()[depth] for p in [*self.commands, *self._groups]
                           if p.split()[:depth] == prefix and len(p.split()) > depth})
            for word in keys:
                path = " ".join([*prefix, word])
                if path in self._groups:
                    out.append({"name": word, "path": path, "help": self._groups[path][2],
                                "for": self._held(path), "writes": False,
                                "json": False, "options": [], "operands": [], "variables": [],
                                "examples": [], "commands": tree([*prefix, word])})
                else:
                    c = self.commands[path]
                    out.append({"name": word, "path": path, "help": c.help,
                                "for": [w for w in AUDIENCES if w in c.audience], "writes": c.writes or False,
                                "json": c.has_json, "options": c.options, "operands": c.operands,
                                "variables": [{"name": k, "help": v} for k, v in c.variables.items()],
                                "examples": c.examples, "commands": []})
            return out
        return {"schema": "pubcli.describe/1", "program": self.name, "version": self.version,
                "summary": self.summary, "options": self.common_options,
                "variables": [{"name": k, "help": v} for k, v in self.variables.items()],
                "exit_codes": [{"code": c.number, "name": c.name} for c in codes.TABLE],
                "commands": tree([])}

    # Running
    def run(self, argv: list[str] | None = None) -> int:
        argv = sys.argv[1:] if argv is None else list(argv)
        ctx: Context | None = None
        args = None
        self._unlist_machine_groups()
        try:
            try:
                args, extra = self.parser.parse_known_args(argv)
                if extra:
                    where = self.parser
                    if getattr(args, "_path", None) in self.commands:
                        where = self.commands[args._path].parser
                    raise _ParseError(f"unrecognized arguments: {' '.join(extra)}", where)
            except _ParseError as e:
                return self._usage(e, argv)
            except SystemExit as e:  # help, --version, --describe
                return int(e.code or 0)
            ctx = Context(self, args, argv)
            result = args._handler(ctx)
            if result not in (None, 0, 1):
                raise TypeError(f"a command returns None, 0 or 1, not {result!r}")
            return int(result or 0)
        except Exit as e:
            return e.code
        except Failure as e:
            code = e.code
            if ctx and ctx.wrote_result and code >= codes.NO_RESULT and e is not ctx.refused:
                code = codes.NO  # a result was written: its own items say what was unknown (B2)
            self._print_failure(ctx, args, code, e.message, e.hint)
            return code
        except KeyboardInterrupt:
            return self._interrupted(ctx)
        except BrokenPipeError:
            with contextlib.suppress(OSError):
                os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return codes.OK
        except Exception as e:  # noqa: BLE001 - the one place an unexpected error is turned into exit 70
            return self._bug(ctx, args, argv, e)
        finally:
            if ctx is not None:
                with contextlib.suppress(OSError):
                    ctx.close()

    def _command_of(self, args) -> str:
        return getattr(args, "_path", "") if args is not None else ""

    def _print_failure(self, ctx, args, code: int, message: str, hint: str | None) -> None:
        command = self._command_of(args)
        chosen = hints.choose(code, command, hint, self.hints)
        err = sys.stderr
        with contextlib.suppress(Exception):
            sys.stdout.flush()
        err.write(redact.redact(f"{self.name}: {hints.clean(message)}") + "\n")
        if chosen:
            err.write(redact.redact(f"hint: {chosen}") + "\n")
        if args is not None and getattr(args, "json", False):
            doc = {"schema": "pubcli.error/1",
                   "error": {"code": code, "name": codes.name_of(code), "message": redact.redact(message),
                             "hint": redact.redact(chosen) if chosen else None}}
            err.write(json.dumps(doc) + "\n")
        err.flush()

    def _usage(self, e: _ParseError, argv: list[str]) -> int:
        message = e.message
        suggestion = None
        choice = re.search(r"invalid choice: '?([^'\s]*)'?.*\(choose from (.*)\)", message)
        if choice:
            options = [c.strip().strip("'\"") for c in choice.group(2).split(",")]
            close = difflib.get_close_matches(choice.group(1), options, n=1)
            suggestion = f"did you mean {close[0]!r}?" if close else None
            message = f"unknown command {choice.group(1)!r}"
        unknown = re.search(r"unrecognized arguments: (.*)", message)
        if unknown:
            words = unknown.group(1).split()
            known = sorted({f for c in self.commands.values() for o in c.options for f in o["flags"]}
                           | {f for o in self.common_options for f in o["flags"]})
            for word in words:
                if word.startswith("-"):
                    close = difflib.get_close_matches(word.split("=")[0], known, n=1)
                    if close:
                        suggestion = f"did you mean {close[0]}?"
                        break
        sys.stderr.write(e.parser.format_usage())
        prog = e.parser.prog
        hint = suggestion or f"run `{prog} --help` for help"
        command = prog[len(self.name):].strip()
        chosen = hints.choose(codes.USAGE, command, hint, self.hints)
        sys.stderr.write(redact.redact(f"{self.name}: {hints.clean(message)}") + "\n")
        if chosen:
            sys.stderr.write(redact.redact(f"hint: {chosen}") + "\n")
        if "--json" in argv:
            doc = {"schema": "pubcli.error/1", "error": {"code": codes.USAGE, "name": "usage",
                                                         "message": redact.redact(message), "hint": chosen}}
            sys.stderr.write(json.dumps(doc) + "\n")
        return codes.USAGE

    def _interrupted(self, ctx) -> int:
        if ctx is not None:
            ctx.cleanup()
        sys.stderr.write(f"{self.name}: interrupted\n")
        return codes.INTERRUPTED

    def _bug(self, ctx, args, argv: list[str], e: Exception) -> int:
        debug = bool(args is not None and getattr(args, "debug", False)) or (ctx is not None and ctx.verbosity >= 4)
        if debug:
            sys.stderr.write(redact.redact("".join(traceback.format_exception(e))))
        message = f"unexpected error: {type(e).__name__}: {e}"
        hint = "this is a bug"
        if self.issues:
            body = (f"Version: {self.name} {self.version}\n"
                    f"Command: {' '.join([self.name, *redact.redact_argv(argv)])}\n"
                    f"Error: {redact.redact(message)}\n")
            link = (f"{self.issues.rstrip('/')}/new?title="
                    f"{urllib.parse.quote(redact.redact(f'{self.name} {self.version}: {type(e).__name__}'))}"
                    f"&body={urllib.parse.quote(body)}")
            hint = f"this is a bug in {self.name}; please report it: {link}"
        self._print_failure(ctx, args, codes.BUG, message, hint)
        return codes.BUG


class Context:
    """What a command's handler gets: its arguments, and how to talk to the user."""

    def __init__(self, program: Program, args, argv: list[str]):
        self.program, self.args, self.argv = program, args, argv
        self.command: str = getattr(args, "_path", "")
        self.wrote_result = False
        self._cleanups: list[Callable[[], None]] = []
        self.refused: Failure | None = None  # a guard's refusal (confirm, secret) keeps its code after a plan
        self._out = None
        quiet, verbose, debug = getattr(args, "quiet", False), getattr(args, "verbose", 0), getattr(args, "debug", False)
        if quiet and (verbose or debug):
            raise UsageError("-q cannot go with -v or -d")
        if debug:
            self.verbosity = LEVELS["debug"]
        elif verbose:
            self.verbosity = min(LEVELS["normal"] + verbose, 3)
        elif quiet:
            self.verbosity = LEVELS["quiet"]
        else:
            given = os.environ.get("PUB_VERBOSITY", "").strip()
            if given and given not in LEVELS:
                raise ConfigError(f"PUB_VERBOSITY is {given!r}; it is one of {', '.join(LEVELS)}")
            self.verbosity = LEVELS.get(given, LEVELS["normal"])
        self.interactive = (not getattr(args, "no_input", False)) and sys.stdin.isatty() and sys.stderr.isatty()
        self.color = self._color()

    def _color(self) -> bool:
        if getattr(self.args, "no_color", False) or os.environ.get("NO_COLOR"):
            return False
        if os.environ.get("FORCE_COLOR", "") not in ("", "0"):
            return True
        return sys.stdout.isatty() and os.environ.get("TERM") != "dumb"

    # stderr: what the user is told, by level, always redacted
    def _say(self, level: int, message: str) -> None:
        if self.verbosity >= level:
            sys.stderr.write(redact.redact(message) + "\n")
            sys.stderr.flush()

    def info(self, message: str) -> None:
        """Progress and notes (hidden by -q)."""
        self._say(1, message)

    def warn(self, message: str) -> None:
        self._say(1, f"{self.program.name}: warning: {message}")

    def verbose(self, message: str) -> None:
        """Shown with -v."""
        self._say(2, message)

    def trace(self, message: str) -> None:
        """Shown with -vv: calls made through integrations."""
        self._say(3, message)

    def debug(self, message: str) -> None:
        """Shown with -d."""
        self._say(4, message)

    # stdout: the result
    @property
    def out(self):
        if self._out is None:
            target = getattr(self.args, "output", "-")
            self._out = sys.stdout if target in (None, "-") else open(target, "w", encoding="utf-8")  # noqa: SIM115
        return self._out

    def print(self, text: str = "") -> None:
        """One piece of the result, on stdout (or the --output file)."""
        self.wrote_result = True
        self.out.write(text + "\n")

    def emit_json(self, doc: dict, version: int = 1) -> None:
        """The result as one JSON document, with `"schema": "TOOL.COMMAND/N"`."""
        schema = f"{self.program.name}.{'.'.join(self.command.split())}/{version}"
        self.print(json.dumps({"schema": schema, **doc}, indent=2))

    def close(self) -> None:
        if self._out is not None and self._out is not sys.stdout:
            self._out.close()
        self._out = None

    def _refuse(self, failure: Failure) -> Failure:
        self.refused = failure
        return failure

    # Writing safely (CLI-07)
    @property
    def dry_run(self) -> bool:
        return bool(getattr(self.args, "dry_run", False))

    def confirm(self, question: str) -> bool:
        """Before a remote write, once its plan is shown: False on --dry-run (stop, exit 0),
        True on --yes or a yes typed on a terminal; otherwise it refuses."""
        if self.dry_run:
            self.info("dry run: nothing was changed")
            return False
        if getattr(self.args, "yes", False):
            return True
        if not self.interactive:
            raise self._refuse(Denied(f"{question} needs an answer, and there is no terminal to ask on",
                         hint="pass --yes to go ahead, or --dry-run to see the plan only"))
        sys.stderr.write(f"{question} [y/N] ")
        sys.stderr.flush()
        answer = sys.stdin.readline().strip().lower()
        if answer not in ("y", "yes"):
            raise No("stopped: nothing was changed")
        return True

    def confirm_name(self, name: str) -> bool:
        """Before a severe write: --confirm must name exactly `name` (or it is typed on a
        terminal). --yes is never enough. False on --dry-run."""
        if self.dry_run:
            self.info("dry run: nothing was changed")
            return False
        given = getattr(self.args, "confirm", None)
        what = self.program.commands[self.command].confirm_what if self.command in self.program.commands else "NAME"
        if given is not None:
            if given != name:
                raise UsageError(f"--confirm names {given!r}, but this changes {name!r}")
            return True
        if not self.interactive:
            raise self._refuse(Denied("this cannot be undone, and there is no terminal to confirm it on",
                                      hint=f"pass --confirm={name} to go ahead"))
        sys.stderr.write(f"This cannot be undone. Type the {what} ({name}) to go ahead: ")
        sys.stderr.flush()
        if sys.stdin.readline().strip() != name:
            raise No("stopped: nothing was changed")
        return True

    # Secrets (CLI-10)
    def secret(self, prompt: str, *, variable: str | None = None, file: str | None = None) -> str:
        """A secret from a file (`--x-file`), the variable CI sets, or a hidden prompt on a
        terminal; never from a flag's value. It is redacted from everything printed after."""
        value = None
        if file:
            try:
                with open(file, encoding="utf-8") as f:
                    value = f.read().strip()
            except FileNotFoundError:
                from .failures import NoInput
                raise NoInput(f"the file {file} does not exist") from None
        elif variable and os.environ.get(variable):
            value = os.environ[variable]
        elif self.interactive:
            value = getpass.getpass(f"{prompt}: ", stream=sys.stderr)
        else:
            raise self._refuse(Denied(f"{prompt} is needed, and there is no terminal to ask for it on",
                                      hint=f"set {variable}" if variable else "give it in a file"))
        redact.add(value)
        return value

    # Ctrl-C (CLI-12)
    def on_interrupt(self, fn: Callable[[], None]) -> None:
        """Run fn if the user presses Ctrl-C (at most CLEANUP_SECONDS for all of them)."""
        self._cleanups.append(fn)

    def cleanup(self) -> None:
        if not self._cleanups:
            return
        sys.stderr.write(f"{self.program.name}: interrupted; cleaning up (press Ctrl-C again to skip)\n")
        sys.stderr.flush()
        alarm = hasattr(signal, "SIGALRM")
        if alarm:
            def stop(*_):
                raise KeyboardInterrupt
            old = signal.signal(signal.SIGALRM, stop)
            signal.alarm(CLEANUP_SECONDS)
        try:
            for fn in reversed(self._cleanups):
                fn()
        except KeyboardInterrupt:
            sys.stderr.write(f"{self.program.name}: cleanup skipped\n")
        finally:
            if alarm:
                signal.alarm(0)
                signal.signal(signal.SIGALRM, old)

    # Configuration
    def env(self, name: str, default: str | None = None) -> str | None:
        return env(name, default)

    def today(self, variable: str | None = None):
        return today(variable)


def env(name: str, default: str | None = None) -> str | None:
    """A variable's value; set but empty counts as not set."""
    value = os.environ.get(name, "")
    return value if value != "" else default


def today(variable: str | None = None):
    """Today's date (UTC), or the YYYY-MM-DD the variable gives, for tests and replays."""
    import datetime as dt
    given = env(variable) if variable else None
    if given:
        try:
            return dt.date.fromisoformat(given)
        except ValueError:
            raise ConfigError(f"{variable} is {given!r}, not a date YYYY-MM-DD") from None
    return dt.datetime.now(dt.UTC).date()


__all__ = ["Command", "Context", "Program", "env", "today"]
