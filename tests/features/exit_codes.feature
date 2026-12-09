Feature: Exit codes
  Every pub* program ends with a code from one table (RULES.md, CLI-03), and a module
  picks a kind of failure, never a number.

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"
    And the program under test is "rsdemo"

  Scenario Outline: Each kind of failure ends with its code
    When I run "<program> fail <kind>"
    Then the exit code is <code>
    And stdout is empty
    And stderr has a line matching "<program>: failing as <kind>"

    Examples:
      | program | kind        | code |
      | pubdemo | no          | 1    |
      | pubdemo | usage       | 2    |
      | pubdemo | bad-data    | 65   |
      | pubdemo | no-input    | 66   |
      | pubdemo | unavailable | 69   |
      | pubdemo | retry       | 75   |
      | pubdemo | denied      | 77   |
      | pubdemo | config      | 78   |
      | rsdemo  | no          | 1    |
      | rsdemo  | usage       | 2    |
      | rsdemo  | bad-data    | 65   |
      | rsdemo  | no-input    | 66   |
      | rsdemo  | unavailable | 69   |
      | rsdemo  | retry       | 75   |
      | rsdemo  | denied      | 77   |
      | rsdemo  | config      | 78   |

  Scenario: A failure that is not of a kind is a bug
    When I run "pubdemo fail bare"
    Then the exit code is 70
    And stderr mentions "raise a kind of failure"

  Scenario: A command that returns a code of its own is a bug
    When I run "pubdemo fail number"
    Then the exit code is 70
    And stderr mentions "a command returns None, 0 or 1, not 4"

  Scenario: An unexpected error is exit 70, with an issue link
    When I run "pubdemo fail bug"
    Then the exit code is 70
    And stderr mentions "pubdemo: unexpected error: RuntimeError: the frobnicator broke"
    And stderr mentions "this is a bug in pubdemo; please report it: https://github.com/Sustenaut/pubdemo/issues/new?title="
    And stderr does not mention "Traceback"

  Scenario: The issue link masks the value of an option whose name says secret
    When I run "pubdemo fail bug --secret-name hunter2-value"
    Then stderr does not mention "hunter2-value"
    And stderr mentions "--secret-name%20%5Bredacted%5D"

  Scenario: A panic in a Rust program is exit 70 with an issue link
    When I run "rsdemo fail bug"
    Then the exit code is 70
    And stderr mentions "rsdemo: unexpected error: the frobnicator broke"
    And stderr mentions "please report it: https://github.com/Sustenaut/rsdemo/issues/new?title="

  Scenario: With -d, an unexpected error shows its traceback
    When I run "pubdemo -d fail bug"
    Then the exit code is 70
    And stderr mentions "Traceback"
    And stderr mentions "RuntimeError: the frobnicator broke"

  Scenario Outline: Once a result is written, a failure to reach a service ends with 1
    When I run "<program> partial"
    Then the exit code is 1
    And it prints "checked: alpha"
    And stderr mentions "beta could not be reached"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario: pubcli prints the table
    Given the program under test is "pubcli"
    When I run "pubcli codes"
    Then it succeeds
    And it prints a line matching " 78  config        *"
    And it prints a line matching "130  interrupted   stopped by Ctrl-C"

  Scenario: pubcli prints the table as JSON
    Given the program under test is "pubcli"
    When I run "pubcli codes --json"
    Then it succeeds
    And the JSON it prints has "schema" equal to "pubcli.codes/1"
    And the JSON it prints has "codes.9.code" equal to "78"
    And the JSON it prints has "codes.9.name" equal to "config"
