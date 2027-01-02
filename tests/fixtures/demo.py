#!/usr/bin/env python3
"""pubdemo: a program built with pubcli, touching every part of it, for the suite to run."""

import sys
import time
from pathlib import Path

from pubcli import BadData, ConfigError, Denied, Exit, No, NoInput, Program, Retry, Unavailable, UsageError, select

program = Program("pubdemo", "1.2.3", summary="Show how a pub* program behaves.",
                  examples=["pubdemo greet --name Ada"], issues="https://github.com/Sustenaut/pubdemo/issues",
                  hints={78: "run `pub rules sync` to rewrite pubrules.json's blocks",
                         "fail/66": "check the file's name"},
                  variables={"PUBDEMO_TOKEN": "the token `token` reads"})

ANYONE, PERSON = ("person", "llm"), ("person",)
KINDS = {"no": No, "usage": UsageError, "bad-data": BadData, "no-input": NoInput, "unavailable": Unavailable,
         "retry": Retry, "denied": Denied, "config": ConfigError}


@program.command("greet", help="Say hello.", examples=["pubdemo greet --name Ada"], audience=ANYONE)
def greet(ctx):
    if ctx.args.json:
        ctx.emit_json({"greeting": f"hello {ctx.args.name}"})
    else:
        ctx.print(f"hello {ctx.args.name}")


greet.option("--name", metavar="NAME", default="world", help="who to greet")
greet.json()
greet.output()


@program.command("fail", help="End with a failure of the kind named.", audience=ANYONE)
def fail(ctx):
    if ctx.args.kind == "bug":
        raise RuntimeError("the frobnicator broke")
    if ctx.args.kind == "bare":
        from pubcli import Failure
        raise Failure("a bare failure")
    if ctx.args.kind == "number":
        return 4
    raise KINDS[ctx.args.kind](f"failing as {ctx.args.kind}", hint=ctx.args.hint)


fail.operand("kind", help="no, usage, bad-data, no-input, unavailable, retry, denied, config, bug, bare, number")
fail.option("--hint", metavar="TEXT", help="the hint to raise it with")
fail.option("--secret-name", metavar="NAME", help="an option whose value is masked in a bug report")
fail.json()


@program.command("partial", help="Write a result, then fail to reach a service.", audience=ANYONE)
def partial(ctx):
    if ctx.args.json:
        ctx.emit_json({"checked": ["alpha"]})
    else:
        ctx.print("checked: alpha")
    raise Unavailable("beta could not be reached")


partial.json()


@program.command("talk", help="Say something at each level of verbosity.", audience=ANYONE)
def talk(ctx):
    ctx.info("normal line")
    ctx.warn("warning line")
    ctx.verbose("verbose line")
    ctx.trace("GET https://api.example/x?token=abc123secret&page=2 Authorization: Bearer abc123secret")
    ctx.debug("debug line")
    ctx.print("done")


@program.command("deploy", help="Change remote state, after showing the plan.", writes="remote", audience=PERSON)
def deploy(ctx):
    ctx.print("plan: change thing")
    if ctx.confirm("Change thing?"):
        Path("deployed.txt").write_text("changed\n")
        ctx.print("changed thing")


@program.command("remove", help="Remove a thing for good.", writes="severe", confirm="THING", audience=PERSON)
def remove(ctx):
    ctx.print(f"plan: remove {ctx.args.thing}")
    if ctx.confirm_name(ctx.args.thing):
        Path("removed.txt").write_text(ctx.args.thing + "\n")
        ctx.print(f"removed {ctx.args.thing}")


remove.operand("thing", help="the thing to remove")


@program.command("tidy", help="Rewrite tidy.txt, which this program owns.", writes="local", audience=ANYONE)
def tidy(ctx):
    path = Path("tidy.txt")
    if path.exists() and path.read_text() == "tidy\n":
        return
    if ctx.args.check:
        ctx.print("would rewrite tidy.txt")
        raise Exit(1)
    path.write_text("tidy\n")
    ctx.print("rewrote tidy.txt")


ITEMS = [("alpha", "a.feature: First"), ("beta", "a.feature: Second"), ("gamma", "b.feature: Third [x]")]


@program.command("pick", help="Choose items by name, glob or list file.", audience=ANYONE)
def pick(ctx):
    chosen = select(ITEMS, patterns=ctx.args.item, list_files=ctx.args.items, names=lambda i: list(i),
                    what="item", allow_all=ctx.args.all_if_none)
    for name, _ in chosen:
        ctx.print(name)


pick.option("--item", metavar="PATTERN", action="append", help="an item's name or a glob (repeatable)")
pick.option("--items", metavar="FILE", action="append", help="a file of patterns, one a line (- for stdin)")
pick.option("--all-if-none", action="store_true", help="choose every item when no selector is given")


@program.command("wait", help="Wait, cleaning up if interrupted.", audience=ANYONE)
def wait(ctx):
    ctx.on_interrupt(lambda: Path("cleaned.txt").write_text("cleaned\n"))
    ctx.info("waiting")
    time.sleep(60)


@program.command("color", help="Say whether colour is on.", audience=ANYONE)
def color(ctx):
    ctx.print("color on" if ctx.color else "color off")


@program.command("token", help="Read a secret, and mention it.", audience=PERSON)
def token(ctx):
    value = ctx.secret("the token", variable="PUBDEMO_TOKEN", file=ctx.args.token_file)
    ctx.info(f"using {value}")
    ctx.print(f"the token has {len(value)} characters")


token.option("--token-file", metavar="FILE", help="read the token from FILE")


@program.command("date", help="Print today's date.", audience=ANYONE)
def date(ctx):
    ctx.print(ctx.today("PUBDEMO_TODAY").isoformat())


program.group("key", help="Keys.")


@program.command("key show", help="Show the key.", audience=ANYONE)
def key_show(ctx):
    ctx.print("key 1")


@program.command("record", help="Write CI's record of a run.", audience=("machine",))
def record(ctx):
    ctx.print("recorded")


program.group("hook", help="What a service calls.")


@program.command("hook run", help="Run the hook.", audience=("machine",))
def hook_run(ctx):
    ctx.print("ran")


program.group("mixed", help="What a service and a person call.")


@program.command("mixed run", help="Run it.", audience=("machine",))
def mixed_run(ctx):
    ctx.print("ran")


@program.command("mixed show", help="Show it.", audience=("person",))
def mixed_show(ctx):
    ctx.print("shown")


if __name__ == "__main__":
    sys.exit(program.run())
