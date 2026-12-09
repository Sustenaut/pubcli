Feature: One verbosity setting
  stdout carries the result only; stderr everything else, by level: -q errors only,
  the default, -v, -vv (calls made through integrations), -d everything. PUB_VERBOSITY
  sets the level; an option wins over it (RULES.md, CLI-05).

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"

  Scenario: By default, notes and warnings but nothing verbose
    When I run "pubdemo talk"
    Then it succeeds
    And it prints:
      """
      done
      """
    And stderr mentions "normal line"
    And stderr mentions "pubdemo: warning: warning line"
    And stderr does not mention "verbose line"

  Scenario: -q prints errors only
    When I run "pubdemo talk -q"
    Then it succeeds
    And stderr is empty

  Scenario: -v says more, but not the calls
    When I run "pubdemo -v talk"
    Then stderr mentions "verbose line"
    And stderr does not mention "api.example"

  Scenario Outline: -vv shows the calls, with every credential masked
    Given the program under test is "rsdemo"
    When I run "<program> talk -vv"
    Then it succeeds
    And stderr has a line matching "GET https://api.example/x?token=[redacted]&page=2 Authorization: Bearer [redacted]"
    And stderr does not mention "abc123secret"
    And stderr does not mention "debug line"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario: -d prints everything
    When I run "pubdemo talk -d"
    Then stderr mentions "debug line"

  Scenario: PUB_VERBOSITY sets the level
    Given the environment sets "PUB_VERBOSITY" to "verbose"
    When I run "pubdemo talk"
    Then stderr mentions "verbose line"

  Scenario: An option wins over PUB_VERBOSITY
    Given the environment sets "PUB_VERBOSITY" to "debug"
    When I run "pubdemo talk -q"
    Then stderr is empty

  Scenario: A PUB_VERBOSITY with no meaning is a configuration error
    Given the environment sets "PUB_VERBOSITY" to "loud"
    When I run "pubdemo talk"
    Then the exit code is 78
    And stderr mentions "PUB_VERBOSITY is 'loud'"

  Scenario Outline: -q cannot go with -v
    Given the program under test is "rsdemo"
    When I run "<program> -q -v talk"
    Then the exit code is 2
    And stderr mentions "-q cannot go with -v or -d"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario: The value of a secret variable never shows
    Given the environment sets "PUBDEMO_TOKEN" to "s3cr3t-value"
    When I run "pubdemo token"
    Then it succeeds
    And it prints "the token has 12 characters"
    And stderr mentions "using [redacted]"

  Scenario: A secret read from a file never shows either
    Given a file "token.txt" holding "file-secret-1"
    When I run "pubdemo token --token-file token.txt"
    Then it succeeds
    And stderr mentions "using [redacted]"
    And stderr does not mention "file-secret-1"

  Scenario: A secret that would need a prompt, with no terminal, is refused
    When I run "pubdemo token"
    Then the exit code is 77
    And stderr has a line matching "hint: set PUBDEMO_TOKEN"

  Scenario: A secret is typed at a hidden prompt on a terminal
    When I run "pubdemo token" on a terminal, answering "typed-secret"
    Then it succeeds
    And it prints "the token has 12 characters"
    And stderr does not mention "using typed-secret"
