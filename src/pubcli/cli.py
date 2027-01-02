"""pubcli's own command line: `pubcli check` and `pubcli codes`, built with pubcli."""

from __future__ import annotations

import os
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, codes
from .check import check_program, clean_environment, parse_programs, read_block, resolve, tokens_in, waive
from .failures import ConfigError, Exit, UsageError
from .program import Program, today

ISSUES = "https://github.com/Sustenaut/pubcli/issues"

program = Program(
    "pubcli", __version__,
    summary="Check that pub* programs behave as pubcli's RULES.md says.",
    examples=["pubcli check", "pubcli check --program pubdeploy=./pubdeploy --json"],
    docs="https://github.com/Sustenaut/pubcli/blob/main/RULES.md", issues=ISSUES,
    hints={78: "see the cli block in pubcli's README"},
)


@program.command(
    "check", help="Run each program as a user would, and report where it breaks a rule.",
    audience=("person", "llm"),
    examples=["pubcli check", "pubcli check --program pubdeploy=./pubdeploy"],
    variables={"PUBCLI_TODAY": "the date exceptions are compared with (YYYY-MM-DD); today when unset"})
def check(ctx):
    found = tokens_in(os.environ)
    if found:
        raise ConfigError(f"refusing to run with a token in the environment: {', '.join(found)}",
                          hint="run in an environment without tokens: the checker runs programs that may use them")
    for name in ctx.args.env or []:
        if tokens_in({name: ""}):
            raise UsageError(f"--env {name} would pass a token on")
    root = Path.cwd()
    if ctx.args.program:
        programs, exceptions = parse_programs(ctx.args.program), []
    else:
        block = read_block(root)
        programs, exceptions = block["programs"], block.get("exceptions", [])
    if ctx.args.only:
        missing = [n for n in ctx.args.only if n not in programs]
        if missing:
            raise UsageError(f"no program is named {', '.join(missing)}")
        programs = {k: v for k, v in programs.items() if k in ctx.args.only}
    resolved = {name: resolve(command, root) for name, command in programs.items()}
    env = clean_environment(os.environ, ctx.args.env or [])
    day = today("PUBCLI_TODAY")
    reports = []
    for name, argv in resolved.items():
        ctx.verbose(f"checking {name}: {' '.join(argv)}")
        report = check_program(name, argv, env, ctx.args.timeout)
        waive(report, exceptions, day)
        reports.append(report)
    count = sum(len(r.findings) for r in reports)
    if ctx.args.json:
        ctx.emit_json({"ok": count == 0, "programs": [
            {"name": r.name, "command": r.command, "findings": [asdict(f) for f in r.findings],
             "waived": r.waived, "skipped": r.skipped} for r in reports]})
    else:
        for r in reports:
            for f in r.findings:
                ctx.print(f"{f.program}{' ' + f.command if f.command else ''}: {f.rule}: {f.message}")
            for s in r.skipped:
                ctx.info(f"{r.name}: skipped: {s}")
    names = ", ".join(r.name for r in reports)
    ctx.info(f"pubcli: {count} finding{'s' if count != 1 else ''} in {names}" if count
             else f"pubcli: {names} follow{'s' if len(reports) == 1 else ''} the rules")
    raise Exit(1 if count else 0)


check.option("--program", metavar="NAME=COMMAND", action="append",
             help="a program to check and how to run it (repeatable); default: pubrules.json's cli.programs")
check.option("--only", metavar="NAME", action="append", help="check only this program (repeatable)")
check.option("--env", metavar="NAME", action="append",
             help="also pass this variable to the programs (repeatable; never a token)")
check.option("--timeout", metavar="SECONDS", type=float, default=30.0,
             help="how long one run may take (default 30)")
check.json()


@program.command("codes", help="Print the exit codes every pub* program uses.", examples=["pubcli codes --json"],
                 audience=("person", "llm"))
def codes_command(ctx):
    if ctx.args.json:
        ctx.emit_json({"codes": [{"code": c.number, "name": c.name, "meaning": c.meaning} for c in codes.TABLE]})
        return
    for c in codes.TABLE:
        ctx.print(f"{c.number:>3}  {c.name:<13} {c.meaning}")


codes_command.json()


def main() -> None:
    sys.exit(program.run())


if __name__ == "__main__":
    main()
