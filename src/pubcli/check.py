"""`pubcli check`: does a program behave as RULES.md says?

The checker runs the program as a user would, from the outside, in a clean
environment (PATH, HOME, CI=true, LANG; A4) and an empty working directory, and
reads its `--describe` (B6) for what it cannot learn by running it. It never
runs a command that writes, and never runs at all while a token is in its own
environment.

The programs come from `--program NAME=COMMAND`, or from the `cli` block of
pubrules.json (A3):

    "cli": {
      "version": 1,
      "programs": {"pubdeploy": "./pubdeploy"},
      "messages": {"77": "ask #ops for the token"},
      "exceptions": [{"program": "pubdeploy", "rule": "CLI-06", "command": "k8s",
                      "reason": "-n means --namespace until pubdeploy moves to pubcli",
                      "expires": "2026-12-31"}]
    }
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import codes
from .failures import ConfigError, NoInput
from .program import AUDIENCES, HELD_SHORT, KEBAB, RESERVED_SHORT
from .redact import SECRET_NAME

BLOCK_VERSION = 1
PASSED = ("PATH", "LANG", "TMPDIR", "SYSTEMROOT")
COMMON = {("-h", "--help"), ("-q", "--quiet"), ("-v", "--verbose"), ("-d", "--debug"), ("--no-input",),
          ("--no-color",), ("-V", "--version"), ("--describe",)}
WRITE_FLAGS = {"local": ["--check"], "remote": ["--dry-run", "--yes"], "severe": ["--dry-run", "--confirm"]}


@dataclass
class Finding:
    program: str
    rule: str
    command: str
    message: str


@dataclass
class Report:
    name: str
    command: str
    findings: list[Finding] = field(default_factory=list)
    waived: list[dict] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def tokens_in(environ) -> list[str]:
    """The variables whose names say they hold a secret (the redaction filter's rule)."""
    return sorted(k for k in environ if SECRET_NAME.search(k))


def clean_environment(environ, extra: list[str]) -> dict[str, str]:
    """PATH, LANG, TMPDIR, CI=true, and the caches where they are: never the user's HOME,
    whose files hold sign-ins (gh, git credentials, netrc, docker, Bitwarden). Each
    program gets a fresh HOME of its own (Runner)."""
    env = {k: environ[k] for k in (*PASSED, *extra) if k in environ}
    env["CI"] = "true"
    env.setdefault("LANG", "C.UTF-8")
    home = Path(environ.get("HOME") or Path.home())
    cache = environ.get("XDG_CACHE_HOME") or str(home / ".cache")
    env["XDG_CACHE_HOME"] = cache
    env["UV_CACHE_DIR"] = environ.get("UV_CACHE_DIR") or str(Path(cache) / "uv")
    return env


def read_block(root: Path) -> dict:
    path = root / "pubrules.json"
    if not path.is_file():
        raise ConfigError("there is no pubrules.json here, and no --program was given",
                          hint="name a program with --program NAME=COMMAND, or run this in the repository's root")
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise ConfigError(f"pubrules.json is not JSON: {e}") from None
    block = config.get("cli") if isinstance(config, dict) else None
    if not isinstance(block, dict):
        raise ConfigError("pubrules.json has no cli block",
                          hint='add "cli": {"version": 1, "programs": {"NAME": "./NAME"}}')
    if block.get("version", BLOCK_VERSION) != BLOCK_VERSION:
        raise ConfigError(f"pubrules.json's cli block is version {block.get('version')!r}; "
                          f"this pubcli reads version {BLOCK_VERSION}")
    programs = block.get("programs")
    if not isinstance(programs, dict) or not programs or not all(
            isinstance(k, str) and isinstance(v, str) and v.strip() for k, v in programs.items()):
        raise ConfigError("pubrules.json's cli.programs maps each program's name to how to run it",
                          hint='such as "programs": {"pubdeploy": "./pubdeploy"}')
    exceptions = block.get("exceptions", [])
    if not isinstance(exceptions, list):
        raise ConfigError("pubrules.json's cli.exceptions is a list")
    for k, e in enumerate(exceptions):
        if not isinstance(e, dict) or not all(isinstance(e.get(key), str) and e.get(key)
                                              for key in ("program", "rule", "reason", "expires")):
            raise ConfigError(f"pubrules.json's cli.exceptions.{k} needs program, rule, reason and expires")
        try:
            dt.date.fromisoformat(e["expires"])
        except ValueError:
            raise ConfigError(f"pubrules.json's cli.exceptions.{k}.expires is not a date YYYY-MM-DD") from None
    return block


def parse_programs(given: list[str]) -> dict[str, str]:
    from .failures import UsageError
    out = {}
    for item in given:
        name, sep, command = item.partition("=")
        if not sep or not name or not command.strip():
            raise UsageError(f"--program takes NAME=COMMAND, not {item!r}")
        out[name] = command
    return out


def resolve(command: str, root: Path) -> list[str]:
    argv = shlex.split(command)
    first = argv[0]
    if "/" in first:
        path = (root / first).resolve()
        if not (path.is_file() and os.access(path, os.X_OK)):
            raise NoInput(f"the program {first} is not there, or cannot be run")
        argv[0] = str(path)
    elif not shutil.which(first):
        raise NoInput(f"the program {first} is not on PATH")
    return argv


class Runner:
    def __init__(self, argv: list[str], env: dict[str, str], timeout: float):
        self.argv, self.timeout = argv, timeout
        self.codes_seen: list[tuple[str, int]] = []
        self.home = tempfile.mkdtemp(prefix="pubcli-home-")
        self.directory = tempfile.mkdtemp(prefix="pubcli-check-")
        self.env = {**env, "HOME": self.home}

    def __call__(self, *args: str):
        words = " ".join(args)
        try:
            done = subprocess.run([*self.argv, *args], cwd=self.directory, env=self.env, capture_output=True,
                                  text=True, timeout=self.timeout, stdin=subprocess.DEVNULL, check=False)
        except subprocess.TimeoutExpired:
            return None
        self.codes_seen.append((words, done.returncode))
        return done

    def close(self):
        shutil.rmtree(self.directory, ignore_errors=True)
        shutil.rmtree(self.home, ignore_errors=True)


def _walk(commands: list[dict]):
    for c in commands:
        yield c
        yield from _walk(c.get("commands") or [])


def _audience(what: str, entry: dict) -> str | None:
    """Why what an entry says about who it is for is wrong, or None."""
    who = entry.get("for")
    if not isinstance(who, list) or not who:
        return f"{what} does not say who it is for (person, llm or machine)"
    unknown = [w for w in who if w not in AUDIENCES]
    if unknown:
        return f"{what} is for {unknown[0]!r}, not one of {', '.join(AUDIENCES)}"
    if "machine" in who and len(who) > 1:
        return f"{what} is for a machine only, or for a person or an LLM, not both"
    if "llm" in who and entry.get("writes") in ("remote", "severe"):
        return f"{what} changes what others share ({entry['writes']}), so it is not for an LLM"
    return None


def static(name: str, doc: dict) -> list[Finding]:
    """What --describe says, against the rules."""
    found: list[Finding] = []

    def add(rule, command, message):
        found.append(Finding(name, rule, command, message))

    present = {tuple(o.get("flags", [])) for o in doc.get("options", [])}
    for flags in sorted(COMMON - present):
        add("CLI-05", "", f"the common option {'/'.join(flags)} is missing")
    every = [("", o) for o in doc.get("options", [])]
    if not doc.get("commands"):
        wrong = _audience("the program", doc)
        if wrong:
            add("CLI-02", "", wrong)
    for c in _walk(doc.get("commands", [])):
        if not c.get("commands"):  # a group is for whoever its commands are for
            wrong = _audience("the command", c)
            if wrong:
                add("CLI-02", c["path"], wrong)
        every += [(c["path"], o) for o in c.get("options", [])]
        if not KEBAB.match(c.get("name", "")):
            add("CLI-01", c["path"], f"the command {c.get('name')!r} is not kebab-case")
        if not (c.get("help") or "").strip():
            add("CLI-11", c["path"], "the command has no help text")
        writes = c.get("writes")
        if writes and writes not in WRITE_FLAGS:
            add("CLI-07", c["path"], f"writes is {writes!r}, not one of local, remote, severe")
        elif writes:
            have = {f for o in c.get("options", []) for f in o.get("flags", [])}
            for flag in WRITE_FLAGS[writes]:
                if flag not in have:
                    add("CLI-07", c["path"], f"a command that writes ({writes}) takes {flag}")
    for path, o in every:
        flags = o.get("flags", [])
        longs = [f for f in flags if f.startswith("--")]
        for f in flags:
            if f.startswith("--"):
                if not KEBAB.match(f[2:]):
                    add("CLI-06", path, f"the option {f} is not --kebab-case")
            elif f in HELD_SHORT:
                add("CLI-06", path, f"the short flag {f} is reserved with no meaning yet")
            elif f not in RESERVED_SHORT:
                add("CLI-06", path, f"the short flag {f} is not one of {' '.join(RESERVED_SHORT)}")
            elif RESERVED_SHORT[f] not in longs:
                add("CLI-06", path, f"the short flag {f} means {RESERVED_SHORT[f]}, not {'/'.join(longs) or 'this'}")
    return found


def _json_lines(text: str) -> list[dict]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                value = json.loads(line)
            except ValueError:
                continue
            if isinstance(value, dict):
                out.append(value)
    return out


def _is_json_result(text: str) -> bool:
    try:
        value = json.loads(text)
    except ValueError:
        lines = [line for line in text.splitlines() if line.strip()]
        return bool(lines) and all(isinstance(v, dict) and "schema" in v for v in _json_lines(text)) \
            and len(_json_lines(text)) == len(lines)
    return isinstance(value, dict) and "schema" in value


def dynamic(name: str, run: Runner, doc: dict | None, report: Report) -> list[Finding]:
    found: list[Finding] = []

    def add(rule, command, message):
        found.append(Finding(name, rule, command, message))

    for flag in ("--help", "-h"):
        done = run(flag)
        if done is None or done.returncode != 0 or not done.stdout.strip():
            add("CLI-11", "", f"`{name} {flag}` does not print help on stdout and exit 0")
    for flag in ("--version", "-V"):
        done = run(flag)
        if done is None or done.returncode != 0 or not re.fullmatch(rf"{re.escape(name)} \S+", done.stdout.strip()):
            add("CLI-06", "", f"`{name} {flag}` does not print `{name} VERSION` and exit 0")
    # A program that is one command and lists operands takes any word as one: a word it
    # cannot find is its own answer, not an unknown command.
    if doc is None or doc.get("commands") or not doc.get("operands"):
        done = run("zz-no-such-command")
        if done is not None and (done.returncode != codes.USAGE or done.stdout.strip()):
            add("CLI-03", "", f"an unknown command exits {done.returncode}, not 2 with nothing on stdout")
    done = run("--zz-no-such-option")
    if done is not None and (done.returncode != codes.USAGE or done.stdout.strip()):
        add("CLI-03", "", f"an unknown option exits {done.returncode}, not 2 with nothing on stdout")
    done = run("--versio")
    if done is not None and done.returncode != codes.USAGE:
        add("CLI-01", "", f"the abbreviation --versio is taken for --version (exit {done.returncode}); "
                          "abbreviations are refused")
    if doc is None:
        return found
    for c in _walk(doc.get("commands", [])):
        words = c["path"].split()
        done = run(*words, "--help")
        if done is None or done.returncode != 0 or not done.stdout.strip():
            add("CLI-11", c["path"], f"`{name} {c['path']} --help` does not print help on stdout and exit 0")
        has_json = any("--json" in o.get("flags", []) for o in c.get("options", []))
        required = any(not op.get("optional") for op in c.get("operands", [])) or any(
            o.get("required") for o in c.get("options", []))
        if not has_json or c.get("writes") or c.get("commands") or required:
            continue
        done = run(*words, "--json")
        if done is None:
            report.skipped.append(f"{c['path']} --json did not finish in {run.timeout:g}s")
            continue
        if done.returncode in (codes.OK, codes.NO):
            if done.stdout.strip() and not _is_json_result(done.stdout):
                add("CLI-05", c["path"], "--json does not print JSON with a schema on stdout")
        else:
            errors = [d for d in _json_lines(done.stderr) if d.get("schema") == "pubcli.error/1"]
            if not errors or (errors[-1].get("error") or {}).get("code") != done.returncode:
                add("CLI-04", c["path"], f"--json failed with {done.returncode} but stderr has no "
                                         "pubcli.error/1 object with that code")
    return found


def check_program(name: str, argv: list[str], env: dict[str, str], timeout: float) -> Report:
    report = Report(name, shlex.join(argv))
    run = Runner(argv, env, timeout)
    try:
        doc = None
        done = run("--describe")
        if done is None or done.returncode != 0:
            report.findings.append(Finding(name, "CLI-02", "", "`--describe` does not answer (build the "
                                                               "command line with pubcli)"))
        else:
            try:
                doc = json.loads(done.stdout)
            except ValueError:
                doc = None
            if not isinstance(doc, dict) or doc.get("schema") != "pubcli.describe/1":
                report.findings.append(Finding(name, "CLI-02", "", "`--describe` does not print pubcli.describe/1"))
                doc = None
        if doc is not None:
            report.findings += static(name, doc)
        report.findings += dynamic(name, run, doc, report)
        for words, code in run.codes_seen:
            if code not in codes.BY_NUMBER:
                report.findings.append(Finding(name, "CLI-03", words, f"exit code {code} is not in the table"))
    finally:
        run.close()
    return report


def waive(report: Report, exceptions: list[dict], today: dt.date) -> list[Finding]:
    """Move findings an unexpired exception covers to `waived`; an expired exception is a finding."""
    mine = [e for e in exceptions if e["program"] == report.name]
    expired = []
    for e in mine:
        if dt.date.fromisoformat(e["expires"]) < today:
            expired.append(Finding(report.name, e["rule"], e.get("command", ""),
                                   f"the exception expired on {e['expires']}: {e['reason']}"))
    live = [e for e in mine if dt.date.fromisoformat(e["expires"]) >= today]
    kept = []
    for f in report.findings:
        hit = next((e for e in live if e["rule"] == f.rule and e.get("command", f.command) == f.command), None)
        if hit:
            report.waived.append({**asdict(f), "reason": hit["reason"], "expires": hit["expires"]})
        else:
            kept.append(f)
    report.findings = kept + expired
    return report.findings
