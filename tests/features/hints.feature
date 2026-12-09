Feature: What the user sees under a failure
  A failure is printed once, last: `TOOL: message`, then its hint. Hints come from the
  module, the project's pubrules.json and the user's config; the most specific key wins,
  then the later source (RULES.md, CLI-04).

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"

  Scenario: The module's hint for a code
    When I run "pubdemo fail config"
    Then the exit code is 78
    And stderr has a line matching "hint: run `pub rules sync` to rewrite pubrules.json's blocks"

  Scenario: The module's hint for one command's code
    When I run "pubdemo fail no-input"
    Then stderr has a line matching "hint: check the file's name"

  Scenario: The hint a failure is raised with is the module's for that command
    When I run "pubdemo fail config --hint \"look in the deploy block\""
    Then stderr has a line matching "hint: look in the deploy block"

  Scenario: The project's hint for a code wins over the module's
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "messages": {"78": "ask #ops in Slack"}}}
      """
    When I run "pubdemo fail config"
    Then stderr has a line matching "hint: ask #ops in Slack"
    And stderr does not mention "pub rules sync"

  Scenario: A hint for the command wins over a hint for the code from a later source
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "messages": {"fail/78": "the project's word for fail"}}}
      """
    And a file "config/pub/config.toml" holding:
      """
      [messages]
      "78" = "the user's word for any 78"
      """
    And the environment sets "XDG_CONFIG_HOME" to "config"
    When I run "pubdemo fail config"
    Then stderr has a line matching "hint: the project's word for fail"

  Scenario: The user's hint wins over the project's for the same key
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "messages": {"78": "the project's word"}}}
      """
    And a file "config/pub/config.toml" holding:
      """
      [messages]
      "78" = "the user's word"
      """
    And the environment sets "XDG_CONFIG_HOME" to "config"
    When I run "pubdemo fail config"
    Then stderr has a line matching "hint: the user's word"

  Scenario: A hint is plain text on one line
    Given a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "messages": {"78": "one\ntwo\u0007"}}}
      """
    When I run "pubdemo fail config"
    Then stderr has a line matching "hint: one two"

  Scenario: An unreadable pubrules.json gives no hints, and the failure still prints
    Given a file "pubrules.json" holding "{not json"
    When I run "pubdemo fail retry"
    Then the exit code is 75
    And stderr has a line matching "pubdemo: failing as retry"

  Scenario: With --json, the failure is also one JSON object on stderr
    When I run "pubdemo fail config --json"
    Then the exit code is 78
    And stdout is empty
    And stderr has a line matching "{"schema": "pubcli.error/1", "error": {"code": 78, "name": "config", "message": "failing as config", "hint": "run `pub rules sync` to rewrite pubrules.json's blocks"}}"

  Scenario: A Rust program takes the project's hint too
    Given the program under test is "rsdemo"
    And a file "pubrules.json" holding:
      """
      {"cli": {"version": 1, "messages": {"69": "the status page says why"}}}
      """
    When I run "rsdemo fail unavailable --json"
    Then the exit code is 69
    And stderr has a line matching "hint: the status page says why"
    And stderr has a line matching "{"error":{"code":69,"hint":"the status page says why","message":"failing as unavailable","name":"unavailable"},"schema":"pubcli.error/1"}"
