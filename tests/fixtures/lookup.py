#!/usr/bin/env python3
"""lookup: a program that is one command and takes free operands, as a Unix filter does
(publet's pub-term resolves any word as a term). Its --describe lists those operands at
the top level, so the checker knows a stray word is an operand, not an unknown command."""

import json
import sys

DOC = {"schema": "pubcli.describe/1", "program": "lookup", "version": "1.0", "summary": "Look words up.",
       "for": ["person", "llm"],
       "options": [{"flags": f, "metavar": None, "takes_value": False, "repeatable": False, "required": False,
                    "help": "a common option"}
                   for f in (["-h", "--help"], ["-q", "--quiet"], ["-v", "--verbose"], ["-d", "--debug"],
                             ["--no-input"], ["--no-color"], ["-V", "--version"], ["--describe"])],
       "operands": [{"name": "word", "metavar": "WORD", "optional": False, "repeatable": True,
                     "help": "a word to look up"}],
       "variables": [], "exit_codes": [], "commands": []}

args = sys.argv[1:]
if "--describe" in args:
    print(json.dumps(DOC))
elif "-h" in args or "--help" in args:
    print("Look words up.\n\nUsage:\n  lookup WORD...")
elif "-V" in args or "--version" in args:
    print("lookup 1.0")
elif any(a.startswith("-") for a in args) or not args:
    sys.exit(print("lookup: unknown option or no WORD", file=sys.stderr) or 2)
else:
    sys.exit(print(f"lookup: no entry for {' '.join(args)}", file=sys.stderr) or 66)
