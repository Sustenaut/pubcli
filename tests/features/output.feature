Feature: Output
  Colour only on a terminal; NO_COLOR and --no-color turn it off, FORCE_COLOR on.
  -o writes the result to a file. Dates come from a variable when a test sets one.

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"

  Scenario: No colour when stdout is not a terminal
    When I run "pubdemo color"
    Then it prints "color off"

  Scenario: FORCE_COLOR turns it on
    Given the environment sets "FORCE_COLOR" to "1"
    When I run "pubdemo color"
    Then it prints "color on"

  Scenario: --no-color wins over FORCE_COLOR
    Given the environment sets "FORCE_COLOR" to "1"
    When I run "pubdemo color --no-color"
    Then it prints "color off"

  Scenario: NO_COLOR wins over FORCE_COLOR
    Given the environment sets "FORCE_COLOR" to "1"
    And the environment sets "NO_COLOR" to "1"
    When I run "pubdemo color"
    Then it prints "color off"

  Scenario: -o writes the result to a file
    When I run "pubdemo greet --name Ada -o hello.txt"
    Then it succeeds
    And stdout is empty
    And the file "hello.txt" holds "hello Ada"

  Scenario: The JSON result names its schema
    When I run "pubdemo greet --name Ada --json"
    Then it prints the JSON:
      """
      {"schema": "pubdemo.greet/1", "greeting": "hello Ada"}
      """

  Scenario: Today comes from the variable a test sets
    Given the environment sets "PUBDEMO_TODAY" to "2026-01-02"
    When I run "pubdemo date"
    Then it prints:
      """
      2026-01-02
      """

  Scenario: A date that is not a date is a configuration error
    Given the environment sets "PUBDEMO_TODAY" to "tomorrow"
    When I run "pubdemo date"
    Then the exit code is 78
    And stderr mentions "PUBDEMO_TODAY is 'tomorrow', not a date YYYY-MM-DD"
