#!/usr/bin/env python3
"""nobody: lookup, a program that is one command, whose --describe doesn't say who it is for."""

import sys
from pathlib import Path

source = (Path(__file__).parent / "lookup.py").read_text().replace('"for": ["person", "llm"],', "")
exec(compile(source.replace("lookup", "nobody"), sys.argv[0], "exec"))
