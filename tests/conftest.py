"""pubcli's suite, on pubtest's steps (its GRAMMAR.md).

The programs it runs, each from its `<NAME>_BIN_DIR` (`Given the program under
test is "NAME"`) and on PATH, so `pubcli check --program NAME=NAME` finds them:

- pubcli: the one installed beside the Python running this suite (`make venv`'s);
- pubdemo: tests/fixtures/demo.py, a program built with the Python library;
- rsdemo: rust/pubcli/examples/rsdemo.rs, built with the Rust crate by cargo here;
- plain: tests/fixtures/plain.py, a program on bare argparse, as pub* modules were.
- liar: tests/fixtures/liar.py, whose --describe breaks the rules the checker reads;
- snoop: tests/fixtures/snoop.py, whose version says whether it sees a ~/.netrc.
- lookup: tests/fixtures/lookup.py, one command with free operands, as a Unix filter is.
- nobody: tests/fixtures/nobody.py, lookup without saying who it is for.

What more than one steps module uses lives here: pytest-bdd registers a step
only in the module that defines it, or in a conftest.
"""

from __future__ import annotations

import os
import pty
import re
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest
from pubtest.core import Result
from pubtest.steps import phrase
from pubtest.steps.result import Current
from pytest_bdd import when

from pubcli.redact import SECRET_NAME

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
CRATE = ROOT / "rust" / "pubcli"


def _launcher(directory: Path, name: str, script: Path) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} {shlex.quote(str(script))} \"$@\"\n")
    path.chmod(0o755)


@pytest.fixture(scope="session", autouse=True)
def programs(tmp_path_factory):
    """Every program the suite runs, built once."""
    bin_dir = tmp_path_factory.mktemp("bin")
    for name, script in (("pubdemo", "demo.py"), ("plain", "plain.py"), ("liar", "liar.py"), ("snoop", "snoop.py"),
                         ("lookup", "lookup.py"), ("nobody", "nobody.py")):
        _launcher(bin_dir, name, FIXTURES / script)
    target = Path(os.environ.get("CARGO_TARGET_DIR", CRATE / "target"))
    # Built by one worker at a time: cargo takes its own lock on the target directory.
    built = subprocess.run(["cargo", "build", "--quiet", "--example", "rsdemo",
                            "--manifest-path", str(CRATE / "Cargo.toml")], capture_output=True, text=True, check=False)
    if built.returncode != 0:
        pytest.fail(f"cargo could not build rsdemo:\n{built.stderr}")
    (bin_dir / "rsdemo").symlink_to(target / "debug" / "examples" / "rsdemo")
    os.environ["PUBCLI_BIN_DIR"] = os.environ.get("PUBCLI_BIN_DIR", str(Path(sys.executable).parent))
    for name in ("PUBDEMO", "PLAIN", "LIAR", "RSDEMO", "SNOOP"):
        os.environ[f"{name}_BIN_DIR"] = str(bin_dir)
    os.environ["PATH"] = os.pathsep.join([str(bin_dir), os.environ["PUBCLI_BIN_DIR"], os.environ["PATH"]])
    return bin_dir


@pytest.fixture(autouse=True)
def no_tokens(monkeypatch, tmp_path):
    """No scenario runs with a token in its environment (the checker refuses to), nor with
    the user's own pub config."""
    for name in list(os.environ):
        if SECRET_NAME.search(name):
            monkeypatch.delenv(name)
    for name in ("PUB_VERBOSITY", "NO_COLOR", "FORCE_COLOR", "PUBCLI_TODAY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "no-config"))


def _argv(pubtest_ctx, command: str) -> list[str]:
    argv = shlex.split(command)
    argv[0] = getattr(pubtest_ctx, "programs", {}).get(argv[0], argv[0])
    return argv


@when(phrase('I run "{command}" and press Ctrl-C once it says "{text}"'), target_fixture="result")
def run_and_interrupt(pubtest_ctx, command, text):
    argv = _argv(pubtest_ctx, command)
    pubtest_ctx.acting()
    proc = subprocess.Popen(argv, cwd=pubtest_ctx.directory or os.getcwd(), stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True)
    said = ""
    deadline = time.monotonic() + 30
    while text not in said and time.monotonic() < deadline:
        line = proc.stderr.readline()
        if not line:
            break
        said += line
    proc.send_signal(signal.SIGINT)
    stdout, stderr = proc.communicate(timeout=30)
    pubtest_ctx.ran(Result(code=proc.returncode, stdout=stdout, stderr=said + stderr, argv=argv))
    return Current(pubtest_ctx)


@when(phrase('I run "{command}" on a terminal, answering "{answer}"'), target_fixture="result")
def run_on_terminal(pubtest_ctx, command, answer):
    """stdin and stderr are a terminal (a pseudo-terminal), stdout a pipe; the answer is typed
    once the program asks."""
    argv = _argv(pubtest_ctx, command)
    pubtest_ctx.acting()
    master, slave = pty.openpty()
    proc = subprocess.Popen(argv, cwd=pubtest_ctx.directory or os.getcwd(), stdin=slave, stderr=slave,
                            stdout=subprocess.PIPE, text=True)
    os.close(slave)
    said = b""
    deadline = time.monotonic() + 30
    while not re.search(rb"(\] |: )$", said) and time.monotonic() < deadline:
        try:
            chunk = os.read(master, 1024)
        except OSError:
            break
        if not chunk:
            break
        said += chunk
    os.write(master, answer.encode() + b"\n")
    stdout = proc.stdout.read()
    proc.wait(timeout=30)
    while True:
        try:
            chunk = os.read(master, 1024)
        except OSError:
            break
        if not chunk:
            break
        said += chunk
    os.close(master)
    stderr = said.decode(errors="replace").replace("\r\n", "\n")
    pubtest_ctx.ran(Result(code=proc.returncode, stdout=stdout, stderr=stderr, argv=argv))
    return Current(pubtest_ctx)
