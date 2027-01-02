# pubcli

One command-line behaviour for every pub* program. pubcli holds:

- [RULES.md](RULES.md): the rules (CLI-01..14), the exit-code table, and what the
  checker checks;
- the Python library `pubcli` (standard library only), on argparse, that every
  Python module builds its command line with;
- the Rust crate in [rust/pubcli](rust/pubcli), on clap, for `pub`, pubrel and publet;
- `pubcli check`, which runs a program as a user would and reports where it breaks a
  rule, from `--program NAME=COMMAND` or pubrules.json's `cli` block.

## A Python program

```python
from pubcli import ConfigError, Program

program = Program("pubdemo", "1.2.3", summary="Show how a pub* program behaves.",
                  examples=["pubdemo greet --name Ada"],
                  issues="https://github.com/Sustenaut/pubdemo/issues",
                  hints={78: "run `pub rules sync` to rewrite pubrules.json's blocks"})


@program.command("greet", help="Say hello.", examples=["pubdemo greet --name Ada"],
                 audience=("person", "llm"))
def greet(ctx):
    if ctx.args.json:
        ctx.emit_json({"greeting": f"hello {ctx.args.name}"})
    else:
        ctx.print(f"hello {ctx.args.name}")


greet.option("--name", metavar="NAME", default="world", help="who to greet")
greet.json()


@program.command("deploy", help="Change remote state.", writes="remote", audience=("person",))
def deploy(ctx):
    ctx.print("plan: change thing")          # the plan is the result
    if ctx.confirm("Change thing?"):         # False on --dry-run; --yes or a terminal's yes
        ...


def main():
    raise SystemExit(program.run())
```

What the program gives every command:

- the common options (`-q`, `-v`, `-vv`, `-d`, `--no-input`, `--no-color`, `-V`,
  `-h`, `--describe`), before or after the command;
- no abbreviations, and "did you mean" on a typo;
- failures as kinds (`ConfigError`, `NoInput`, `Unavailable`, `Retry`, `Denied`,
  `BadData`, `No`, `UsageError`), printed once, last, with the hint from the module,
  the project or the user; anything unexpected as exit 70 with an issue link;
- `writes="local"` adds `--check`, `"remote"` adds `--dry-run`/`--yes`, `"severe"`
  adds `--dry-run`/`--confirm=NAME`, and `ctx.confirm()` / `ctx.confirm_name()` do the
  asking and refusing;
- `audience=` says who it is for: `"person"`, `"llm"` or both, or `"machine"` alone,
  which leaves it out of the help; `--describe` prints it as `for`;
- `ctx.info/verbose/trace/debug`, all through one redaction filter;
  `ctx.secret()` for a token from a file, CI's variable or a hidden prompt;
- `ctx.on_interrupt()` for Ctrl-C cleanup, exit 130;
- `select()` for names, globs and list files; `today()` and `env()`.

A module's mistake in its own options (a short flag outside the set, a name that is
not kebab-case) stops it loading, so no user ever sees it.

## A Rust program

See [rust/pubcli/examples/rsdemo.rs](rust/pubcli/examples/rsdemo.rs). The crate is
not on crates.io yet; depend on this repository's release tag.

## Checking a program

```sh
pubcli check --program pubdeploy=./pubdeploy
pubcli check            # the programs pubrules.json's cli block names
pubcli codes            # the exit-code table
```

## Developing

`make venv` builds the environment, `make check` runs what CI runs: the managed
files' check and the Gherkin suite (pytest-bdd, on pubtest's steps), which also builds
the Rust example with cargo and checks it with `pubcli check`.
