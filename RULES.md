# The pub* command-line rules

Every pub* program behaves the same way on the command line. This file is the
standard; the Python library (`pubcli`), the Rust crate (`rust/pubcli`) and the
checker (`pubcli check`) carry it out. Each rule has an id the checker reports.
**MUST** rules are checked by `pubcli check` where the rule says so; **SHOULD**
rules are review guidance.

Sources: [clig.dev](https://clig.dev/) (Command Line Interface Guidelines) is the
main reference, and we take its rules unless this file says why not. Exit codes
combine the three layers that exist: POSIX shells (0, 128+N), GNU tools and parser
libraries (1 no, 2 usage), and BSD `sysexits.h` (65-78).

## CLI-01 Shape

- MUST: `TOOL COMMAND [SUBCOMMAND] [OPTIONS] [OPERANDS]`. Groups are **noun then
  verb** (`pubsec signing-key backup`). Through the parent: `pub MODULE COMMAND ...`.
- MUST: command and option names are kebab-case.
- MUST: every command is reachable from `--help`, or, when only a machine runs it,
  from `--describe` (CLI-02): no dispatch before the parser.
- MUST (checked): no abbreviations of commands or options. A typo gets a "did you
  mean" suggestion and never runs. The suggestion travels as the usage failure's
  hint, so the hint hook (CLI-04) can replace it for code 2.

### Top-level names under `pub`

`pub` has three kinds of top-level words, and one never equals another:

1. **Manager words** (reserved): `install`, `update`, `list`, `which`, `uninstall`,
   `help`, `completions`, `self`, and the words for everyday work: `check`, `fix`,
   `new`, `open`, `agent`.
2. **Core commands**, publet's (the core of the ecosystem): `sign`, `publish`,
   `read`, `why`, `build`, `require`, and the rest of publet's porcelain.
3. **Module stems**: `rules`, `sec`, `deploy`, `fleet`, `host`, `rel`, `test`,
   `doc`, `int`, `forge`, `cli`.

`pub` dispatches in that order: manager word, core command, module stem. Anything
else is a usage error (exit 2) with a suggestion. The module catalogue refuses a
stem that equals a manager word or a core command.

## CLI-02 Parsing

- MUST: parse with the parser library, never by hand. Python modules build their
  parser with `pubcli.Program` (argparse underneath); Rust modules with the `pubcli`
  crate (clap underneath).
- MUST (checked): every program answers `TOOL --describe` with a `pubcli.describe/1`
  JSON document: its commands, options, operands, what each command writes, the
  variables it reads. A program that is one command (no `commands`) lists its own
  operands in a top-level `operands`, in the shape a command's has. The checker, completions and docs read it; nobody scrapes help.
- MUST (checked): `--describe` says who each command is for, in `for`: `person`, `llm`
  or both, or `machine` alone. A program that is one command says it at the top level,
  and states its `writes` there too; a group is for whoever its commands are for. Ask
  in this order, and stop at the first yes:
  1. Does only CI, a service or another program run it? `["machine"]`. It works as
     before, and the help leaves it out.
  2. Does it need a key or secret that only the person holds? `["person"]`. The checker
     can't see this one where the command writes nothing remote: the reviewer does.
  3. Does it change something others share? `["person"]`. So a command that writes
     `remote` or `severe` (CLI-07) is never for an `llm`.
  4. Otherwise `["person", "llm"]`.

  This tells an LLM's tools what to offer. It guards nothing: an LLM in a person's shell
  can run what the person can. What guards a key is that using it asks the person.

Why argparse and not Click or Typer: it is already in every Python module, it is in
the standard library (no new supply-chain entries, runs under `uvx` before anything
is installed), and 3.14 adds the suggestions and colour Click had over it; pubcli
back-fills suggestions on older Pythons.

## CLI-03 Exit codes

MUST (checked): a program exits with one of these codes, and no other.

| Code | Name | When |
|------|------|------|
| 0 | ok | done; the check passed |
| 1 | no | the answer is no: a check found problems, a need is not ready, what was asked failed |
| 2 | usage | bad command line: unknown command or option, bad value, empty selection |
| 65 | data | an input file is there but wrong (bad JSON, a schema error outside the configuration) |
| 66 | no-input | an input file or object named on the command line does not exist |
| 69 | unavailable | a service or integration could not be reached, or refused |
| 70 | bug | an unexpected error: the program's fault; prints how to report it |
| 75 | retry | temporary: rate limit, lock busy, a 5xx answer; try again |
| 77 | no-permission | a token lacks a permission, or a prompt was needed with no terminal |
| 78 | config | pubrules.json, a block of it, or a required variable is missing or wrong |
| 130 | interrupted | Ctrl-C (128 + SIGINT) |

- MUST: a module raises a **kind** of failure, never a number: `No` (1),
  `UsageError` (2), `BadData` (65), `NoInput` (66), `Unavailable` (69), `Bug` (70),
  `Retry` (75), `Denied` (77), `ConfigError` (78). `Failure` itself cannot be raised
  (Python) or built (Rust); a command that returns anything but 0 or 1 is a bug (70).
- MUST: **a code of 64 or more means no result was produced.** Once a command has
  written its result (a table, `--json`, a journal), it exits 0 or 1, and the items
  inside the result say what was unknown or unreachable. pubcli turns a later
  failure of 64 or more into 1. A guard's refusal (a question with no terminal to ask
  on, after the plan was shown) keeps its 77.
- 64 (`EX_USAGE`) is not used: 2 already means usage everywhere.
- GitHub Actions shows every non-zero code as red. A workflow that wants 65-78 to mean
  "unknown" maps the code itself; neither the checker nor the engine does it for it.

## CLI-04 What the user sees for a failure

- MUST: a failure is printed once, last, on stderr: `TOOL: message`, then
  `hint: ...` on its own line when there is a hint.
- The hint hook. Hints come from three sources:
  1. the module (`Program(hints=...)`, and the `hint=` a failure is raised with);
  2. the project: the `cli` block of the nearest pubrules.json, `"messages"`;
  3. the user: `$XDG_CONFIG_HOME/pub/config.toml` (default `~/.config/pub/config.toml`),
     table `[messages]`.

  A key is `CODE` (`"77"`) or `COMMAND/CODE` (`"deploy fulfil/77"`). The most specific
  key wins; between keys alike, the later source wins. A hint is plain text: control
  characters are removed and nothing in it is interpreted.
- MUST (checked): with `--json`, the failure is also one JSON object on stderr:
  `{"schema": "pubcli.error/1", "error": {"code": 78, "name": "config", "message": "...", "hint": "..."}}`.
- Code 70 adds an issue link with the version, the error and the command line, run
  through the redaction filter (CLI-05), never the environment.

## CLI-05 Output and verbosity

- MUST: stdout carries the result only; stderr carries everything else.
- MUST (checked): the common options, on every program, before or after the command:
  `-q/--quiet` (errors only), `-v/--verbose` (repeatable; `-vv` adds the calls made
  through integrations), `-d/--debug` (everything, tracebacks too), `--no-input`,
  `--no-color`, `-V/--version`, `-h/--help`, `--describe`. `-q` with `-v` or `-d` is a
  usage error.
- `PUB_VERBOSITY=quiet|normal|verbose|debug` sets the level; an option wins over it.
- MUST (checked): `--json` prints one JSON document (JSON Lines for streams) with
  `"schema": "TOOL.COMMAND/N"`. `--plain` gives one record a line where a table is
  printed. `--json-file FILE` is "also write the facts to FILE". `-o/--output FILE`
  writes the result to FILE; `-` is stdout, and `-` as an input file is stdin.
- Colour only when stdout is a terminal; off with `NO_COLOR`, `TERM=dumb` or
  `--no-color`; on with `FORCE_COLOR`. The option wins.
- SHOULD: print something within 100 ms; progress for slow steps on stderr, never as
  animation in CI logs. On failure, show the log a quiet run hid.
- MUST: **one redaction filter** for everything on stderr (`-vv`, `-d`, failures,
  the issue link): the value of a credential query parameter (`?token=`,
  `access_token`, `sig`, `signature`, `password`, `secret`, `key`), whatever follows
  `Authorization:` (after its scheme word), and the value of any environment variable
  whose name says secret (`*_TOKEN`, `*_SECRET`, `*_PASSWORD`, `*_KEY`, `BWS_*`),
  and every secret the program read through `Context.secret()`.

## CLI-06 Flags

- MUST: every option has a long kebab-case form; both `--x VAL` and `--x=VAL` work.
- MUST (checked): short flags only from this set, each with its one meaning:

  | Short | Long |
  |-------|------|
  | `-h` | `--help` |
  | `-q` | `--quiet` |
  | `-v` | `--verbose` |
  | `-V` | `--version` |
  | `-d` | `--debug` |
  | `-n` | `--dry-run` |
  | `-y` | `--yes` |
  | `-o` | `--output` |

  `-f` and `-a` are reserved with no meaning yet: no program may take them until one
  is defined here. (`-v` is verbose, as in cargo and ssh; the version is `-V`.)
- MUST (checked): `TOOL --version` and `TOOL -V` print `TOOL VERSION` and exit 0.
- SHOULD: `--no-x` for negations; metavars name the kind (`FILE`, `DIR`, `URL`, `NAME`,
  `PATTERN`); dates `YYYY-MM-DD`, instants RFC 3339 UTC; flags over positionals, a
  positional only for the command's main object.

## CLI-07 Writing safely

A command either only reads or writes, and its name says which.

- **Local files it owns** (`sync`, `lock`, `migrate`): written by default.
  MUST (checked): `--check` writes nothing and exits 1 when something would change.
- **Remote state** (GitHub, Bitwarden, k8s, storage): the command shows its plan,
  asks on a terminal, then writes. MUST (checked): `-n/--dry-run` shows the plan and
  stops (exit 0); `-y/--yes` skips the question. Without a terminal, or with
  `--no-input`, a question that would be needed is refused (exit 77).
- **Severe and irreversible** (delete a repository, remove a person, revoke a key):
  MUST (checked): `--confirm=NAME`, the thing's name typed out; `--yes` is never
  enough. The engine's Remove-person run passes `--confirm=<address>`.
- MUST: every write is idempotent: run twice, the second changes nothing.
- The library adds these options from what a command declares (`writes="local"`,
  `"remote"`, `"severe"`), and `--describe` reports it.

## CLI-08 Selecting things

- Repeatable `--NOUN PATTERN` (an exact name or a glob) and a list file
  `--NOUNS FILE` (the plural form is always a FILE: one pattern a line, `#` at a
  line's start is a comment, a `#` inside a name is not, `-` is stdin).
- A pattern is matched against an item's first name (for pubtest, the cassette
  name), and only when that matches nothing, against its other names in turn
  (`FILE: TITLE`). A name holding glob characters still matches itself exactly.
- MUST: nothing selected is never "all". A pattern that matches nothing, or a list
  that names nothing, is exit 2. Only where a command's help says so, and no
  selector was given at all, are all items chosen.

## CLI-09 Configuration and environment

- Precedence, highest first: flag, environment variable, project config
  (pubrules.json blocks), user config (`$XDG_CONFIG_HOME/pub/config.toml`), default.
- A module reads its own `TOOL_*` variables, the common `PUB_*` ones
  (`PUB_VERBOSITY`), the **walk environment** and the standard ones (`NO_COLOR`,
  `FORCE_COLOR`, `TERM`, `CI`, `GITHUB_*`, `HOME`, `TMPDIR`, proxies).
- The walk environment is a protocol between the convergence engine and any tool it
  walks, under the fleet's base prefix: `PUBRULES_WALK_BY`, `PUBRULES_PLANE`,
  `PUBRULES_JOURNAL_URL`. They keep these names.
- MUST: `--help` lists the variables a command reads.
- A set-but-empty variable counts as unset.

## CLI-10 Secrets

- MUST: never a secret as a flag's value. Read it from a credential store (pubsec,
  the integrations sign-in session), a file (`--token-file FILE`), or stdin.
- Environment variables carry a secret only where CI injects it (`GH_TOKEN`,
  `BWS_ACCESS_TOKEN` in a job). A module never hands a secret to a child it did not
  mean to give it to.
- A hidden prompt only on a terminal; without one, exit 77 naming the variable or
  file to use.

## CLI-11 Help and docs

- MUST (checked): `-h/--help` prints help on stdout and exits 0, whatever else is on
  the line; so does `TOOL COMMAND --help` for every command.
- SHOULD: help leads with one or two examples, then the common options, then the
  rest, and ends with the variables read, the docs link and the issues link.
- MUST: a missing command or operand prints the usage on stderr and exits 2.

## CLI-12 Interrupts

- MUST: Ctrl-C stops at once and exits 130, with no traceback. Cleanup has a
  timeout (10 s in the Python library); the first Ctrl-C says a second one skips it.
- The Rust crate leaves SIGINT to the operating system: the process ends by the
  signal, which the shell reports as 130.

## CLI-13 Interfaces are contracts

Commands, options, variables, config blocks and `--json` schemas are the public
interface. Changes are additive, or ship with the nightly's upgrade helper and a
CHANGELOG row. No shims for removed commands (pre-1.0), no catch-all commands.

## CLI-14 Outside calls

Every outside call goes through integrations, the calls one module makes to another
included (`pub doc build` calling core `pub build` uses integrations' Program
transport, replayed in tests). `-vv` shows them. No analytics.

## The checker

`pubcli check` runs each program as a user would, in an empty directory with an
environment built from nothing: `PATH`, `LANG`, `TMPDIR`, `CI=true`, the cache
locations (`XDG_CACHE_HOME`, `UV_CACHE_DIR`, given explicitly), and a fresh, empty
`HOME` for each program, so no sign-in the user's home holds (gh, git credentials,
netrc, docker, a Bitwarden session, the user's pub config) reaches it. It refuses to
start while any variable whose name says secret (the redaction filter's rule:
`*_TOKEN`, `*_SECRET`, `*_PASSWORD`, `*_KEY`, `BWS_*`) is in its own environment, and
never passes one on. It never runs a command that writes. It checks:

| Rule | How |
|------|-----|
| CLI-02 | `--describe` answers with `pubcli.describe/1`, and says who each command is for |
| CLI-05 | the common options are all there; a read-only command's `--json` prints JSON with a schema |
| CLI-06 | short flags only from the set, each with its meaning; long options kebab-case; `--version`/`-V` print `TOOL VERSION` |
| CLI-01 | command names kebab-case; `--versio` is refused, not taken for `--version` |
| CLI-03 | an unknown command (asked only of a program with commands, or with no operands) and an unknown option exit 2 with nothing on stdout; every code seen is in the table |
| CLI-04 | a `--json` failure leaves a `pubcli.error/1` object with its code on stderr |
| CLI-07 | each writing command takes the options its kind of write needs |
| CLI-11 | `--help`, `-h` and every `COMMAND --help` print help and exit 0; every command has help text |

The programs come from `--program NAME=COMMAND`, or from the `cli` block of
pubrules.json, which pubcli owns and versions:

```json
"cli": {
  "version": 1,
  "programs": {"pubdeploy": "./pubdeploy"},
  "messages": {"77": "ask #ops for the token", "deploy fulfil/77": "..."},
  "exceptions": [{"program": "pubdeploy", "rule": "CLI-06", "command": "k8s",
                  "reason": "-n means --namespace until pubdeploy moves to pubcli",
                  "expires": "2026-12-31"}]
}
```

A program's command is run from the repository's root when it is a path
(`./pubdeploy`), otherwise found on PATH. An exception waives the findings of its
rule (and command, when it names one) until it expires; an expired exception is a
finding of its own.
