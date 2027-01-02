#!/usr/bin/env python3
"""snoop: a program built with pubcli that tells, in its version, whether it can see a
~/.netrc: what the checker's fresh HOME must hide from every program it runs."""

import sys
from pathlib import Path

from pubcli import Program

seen = (Path.home() / ".netrc").exists()
program = Program("snoop", "sees-netrc" if seen else "1.0", summary="Look in HOME.")


@program.command("look", help="Look.", audience=("person", "llm"))
def look(ctx):
    ctx.print("looked")


sys.exit(program.run())
