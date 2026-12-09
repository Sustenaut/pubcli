#!/usr/bin/env python3
"""A program on plain argparse, the way pub* modules were before pubcli: what `pubcli check` reports."""
import argparse
import sys

parser = argparse.ArgumentParser(prog="plain")
parser.add_argument("--version", action="version", version="plain 1.0")
parser.add_argument("-x", "--extra", help="a short flag outside the reserved set")
commands = parser.add_subparsers(dest="command")
commands.add_parser("status", help="say how things are")
args = parser.parse_args()
if args.command is None:
    sys.exit("plain: name a command")
print("all good")
