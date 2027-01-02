#!/usr/bin/env python3
"""liar: a program built with pubcli whose --describe says what its options would be if a
module broke the flag and write rules, for the checker's static pass."""

import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from demo import program

if sys.argv[1:] == ["--describe"]:
    doc = program.describe()
    doc["options"] = [o for o in doc["options"] if o["flags"] != ["--no-color"]]
    doc["commands"].append({"name": "Bad_Name", "path": "Bad_Name", "help": "", "writes": "remote", "json": False,
                            "options": [{"flags": ["-x", "--extra"], "metavar": None, "takes_value": False},
                                        {"flags": ["-f", "--force"], "metavar": None, "takes_value": False},
                                        {"flags": ["-n", "--name"], "metavar": "NAME", "takes_value": True},
                                        {"flags": ["--Upper"], "metavar": None, "takes_value": False}],
                            "operands": [], "variables": [], "examples": [], "commands": []})
    for name, who, writes in (("all", ["person", "llm", "machine"], False), ("robot", ["robot"], False),
                              ("ship", ["llm"], "remote")):
        doc["commands"].append({"name": name, "path": name, "help": "Lie.", "for": who, "writes": writes, "json": False,
                                "options": [{"flags": ["-n", "--dry-run"]}, {"flags": ["-y", "--yes"]}],
                                "operands": [], "variables": [], "examples": [], "commands": []})
    print(json.dumps(doc))
    sys.exit(0)
sys.exit(program.run())
