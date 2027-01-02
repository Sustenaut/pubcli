Feature: pubcli check
  The checker runs a program as a user would, from outside, in a clean environment and
  an empty directory, reads its --describe, and reports each place it breaks a rule.
  It never runs a command that writes, and never runs with a token in its environment.

  Background:
    Given a scratch directory
    And the program under test is "pubcli"

  Scenario Outline: A program built with pubcli follows the rules
    When I run "pubcli check --program <program>=<program>"
    Then it succeeds
    And stdout is empty
    And stderr mentions "pubcli: <program> follows the rules"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |
      | pubcli  |

  Scenario: A program on bare argparse breaks the rules
    When I run "pubcli check --program plain=plain"
    Then the exit code is 1
    And it prints a line matching "plain: CLI-02: `--describe` does not answer*"
    And it prints a line matching "plain: CLI-06: `plain -V` does not print `plain VERSION` and exit 0"
    And it prints a line matching "plain: CLI-01: the abbreviation --versio is taken for --version*"

  Scenario: A program that takes free operands is not asked about an unknown command
    A program with no commands whose --describe lists operands takes any word as one,
    so a word it cannot find is its own answer (here 66), not an unknown command.
    When I run "pubcli check --program lookup=lookup"
    Then it succeeds
    And stderr mentions "pubcli: lookup follows the rules"

  Scenario: What --describe says is checked against the rules
    When I run "pubcli check --program liar=liar"
    Then the exit code is 1
    And it prints a line matching "liar: CLI-05: the common option --no-color is missing"
    And it prints a line matching "liar Bad_Name: CLI-01: the command 'Bad_Name' is not kebab-case"
    And it prints a line matching "liar Bad_Name: CLI-11: the command has no help text"
    And it prints a line matching "liar Bad_Name: CLI-07: a command that writes (remote) takes --dry-run"
    And it prints a line matching "liar Bad_Name: CLI-06: the short flag -x is not one of*"
    And it prints a line matching "liar Bad_Name: CLI-06: the short flag -f is reserved with no meaning yet"
    And it prints a line matching "liar Bad_Name: CLI-06: the short flag -n means --dry-run, not --name"
    And it prints a line matching "liar Bad_Name: CLI-06: the option --Upper is not --kebab-case"
    And it prints a line matching "liar Bad_Name: CLI-02: the command does not say who it is for*"
    And it prints a line matching "liar all: CLI-02: the command is for a machine only, or for a person or an LLM, not both"
    And it prints a line matching "liar robot: CLI-02: the command is for 'robot', not one of person, llm, machine"
    And it prints a line matching "liar ship: CLI-02: the command changes what others share (remote), so it is not for an LLM"

  Scenario: A program that is one command says who it is for at the top level
    When I run "pubcli check --program nobody=nobody"
    Then the exit code is 1
    And it prints "nobody: CLI-02: the program does not say who it is for (person, llm or machine)"

  Scenario: The programs come from pubrules.json's cli block
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "programs": {"pubdemo": "pubdemo", "rsdemo": "rsdemo"}}}
      """
    When I run "pubcli check"
    Then it succeeds
    And stderr mentions "pubcli: pubdemo, rsdemo follow the rules"

  Scenario: --only checks one program of the block
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "programs": {"pubdemo": "pubdemo", "plain": "plain"}}}
      """
    When I run "pubcli check --only pubdemo"
    Then it succeeds

  Scenario: A program run from the repository, by its path
    Given a file "bin/demo" copied from "tests/fixtures/plain.py"
    And the file "bin/demo" is executable
    And a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "programs": {"plain": "./bin/demo"}}}
      """
    When I run "pubcli check"
    Then the exit code is 1
    And it prints "plain: CLI-02"

  Scenario: An exception waives a finding until it expires
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "programs": {"plain": "plain"}, "exceptions": [
        {"program": "plain", "rule": "CLI-02", "reason": "moves to pubcli next", "expires": "2026-12-31"},
        {"program": "plain", "rule": "CLI-06", "reason": "moves to pubcli next", "expires": "2026-12-31"},
        {"program": "plain", "rule": "CLI-01", "reason": "moves to pubcli next", "expires": "2026-12-31"}]}}
      """
    And the environment sets "PUBCLI_TODAY" to "2026-12-09"
    When I run "pubcli check --json"
    Then it succeeds
    And the JSON it prints has "ok" equal to "true"
    And the JSON it prints has "programs.0.waived.0.reason" equal to "moves to pubcli next"

  Scenario: An expired exception is a finding of its own
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "programs": {"plain": "plain"}, "exceptions": [
        {"program": "plain", "rule": "CLI-02", "reason": "moves to pubcli next", "expires": "2026-12-08"}]}}
      """
    And the environment sets "PUBCLI_TODAY" to "2026-12-09"
    When I run "pubcli check"
    Then the exit code is 1
    And it prints "plain: CLI-02: the exception expired on 2026-12-08: moves to pubcli next"
    And it prints "plain: CLI-02: `--describe` does not answer"

  Scenario: The report as JSON
    When I run "pubcli check --program plain=plain --json"
    Then the exit code is 1
    And the JSON it prints has "schema" equal to "pubcli.check/1"
    And the JSON it prints has "ok" equal to "false"
    And the JSON it prints has "programs.0.findings.0.rule" equal to "CLI-02"

  Scenario: The checker refuses to run with a token in its environment
    Given the environment sets "GH_TOKEN" to "not-a-real-one"
    When I run "pubcli check --program pubdemo=pubdemo"
    Then the exit code is 78
    And stderr mentions "refusing to run with a token in the environment: GH_TOKEN"

  Scenario Outline: The checker refuses to run with any variable whose name says secret
    Given the environment sets "<name>" to "not-a-real-one"
    When I run "pubcli check --program pubdemo=pubdemo"
    Then the exit code is 78
    And stderr mentions "refusing to run with a token in the environment: <name>"

    Examples:
      | name             |
      | DATA_APP_KEY     |
      | SONAR_SECRET     |
      | BWS_ACCESS_TOKEN |
      | DB_PASSWORD      |

  Scenario: A program the checker runs sees a fresh HOME, not the user's
    Given a file "home/.netrc" holding "machine github.com password not-real"
    And the environment sets "HOME" to "home"
    And the program under test is "snoop"
    When I run "pubcli check --program snoop=snoop"
    Then it succeeds
    And stderr mentions "pubcli: snoop follows the rules"

  Scenario: Run directly, the same program sees the user's HOME
    Given a file "home/.netrc" holding "machine github.com password not-real"
    And the environment sets "HOME" to "home"
    And the program under test is "snoop"
    When I run "snoop --version"
    Then it prints "snoop sees-netrc"

  Scenario: The checker passes no token on, even when asked
    When I run "pubcli check --program pubdemo=pubdemo --env DEPLOY_TOKEN"
    Then the exit code is 2
    And stderr mentions "--env DEPLOY_TOKEN would pass a token on"

  Scenario: A program the checker cannot start
    When I run "pubcli check --program nope=./no-such-program"
    Then the exit code is 66
    And stderr mentions "the program ./no-such-program is not there"

  Scenario: Neither --program nor pubrules.json
    When I run "pubcli check"
    Then the exit code is 78
    And stderr mentions "there is no pubrules.json here"

  Scenario: A cli block of a version this pubcli does not read
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 2, "programs": {"pubdemo": "pubdemo"}}}
      """
    When I run "pubcli check"
    Then the exit code is 78
    And stderr mentions "this pubcli reads version 1"

  Scenario: An exception without its reason or expiry
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "programs": {"plain": "plain"}, "exceptions": [{"program": "plain", "rule": "CLI-02"}]}}
      """
    When I run "pubcli check"
    Then the exit code is 78
    And stderr mentions "cli.exceptions.0 needs program, rule, reason and expires"

  Scenario: A --program without its command
    When I run "pubcli check --program pubdemo"
    Then the exit code is 2
    And stderr mentions "--program takes NAME=COMMAND"
