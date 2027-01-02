"""Scenarios of parsing.feature, on pubtest's steps and the suite's own (conftest.py)."""

from pytest_bdd import scenarios

scenarios("parsing.feature")


from pubtest.steps import phrase
from pytest_bdd import when

from pubcli import Program


def _program():
    return Program("probe", "0.0.0", summary="A program a scenario defines.")


@when(phrase('a program defines the option "{flags}"'))
def defines_option(pubtest_ctx, flags):
    words = tuple(f.strip() for f in flags.split(","))
    pubtest_ctx.attempt(lambda: _program().command("run", help="Run.").option(*words, action="store_true"))


@when(phrase('a program defines a command for "{who}"'))
def defines_a_command_for(pubtest_ctx, who):
    audience = tuple(w.strip() for w in who.split(","))
    pubtest_ctx.attempt(lambda: _program().command("run", help="Run.", audience=audience))


@when(phrase('a program defines the command "{name}"'))
def defines_command(pubtest_ctx, name):
    pubtest_ctx.attempt(lambda: _program().command(name, help="A command."))


@when("a program defines a severe command with nothing to confirm")
def defines_severe(pubtest_ctx):
    pubtest_ctx.attempt(lambda: _program().command("remove", help="Remove.", writes="severe"))
