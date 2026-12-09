Feature: Selecting named things
  An exact name or a glob, matched against an item's first name, then its other names;
  list files with comments, `-` for stdin. Nothing selected is never "all"
  (RULES.md, CLI-08).

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"

  Scenario: An exact name
    When I run "pubdemo pick --item beta"
    Then it prints:
      """
      beta
      """

  Scenario: A glob, in the items' own order, each once
    When I run "pubdemo pick --item g* --item *a --item alpha"
    Then it prints:
      """
      alpha
      beta
      gamma
      """

  Scenario: A pattern that matches no first name is tried against the other names
    When I run "pubdemo pick --item \"a.feature: *\""
    Then it prints:
      """
      alpha
      beta
      """

  Scenario: A name holding glob characters matches exactly
    When I run "pubdemo pick --item \"b.feature: Third [x]\""
    Then it prints:
      """
      gamma
      """

  Scenario: A list file, with comments
    Given a file "items.txt" holding:
      """
      # the ones that failed
      gamma

      a.feature: First
      """
    When I run "pubdemo pick --items items.txt"
    Then it prints:
      """
      alpha
      gamma
      """

  Scenario: The list on stdin
    When I run "pubdemo pick --items -" with the input:
      """
      beta
      """
    Then it prints:
      """
      beta
      """

  Scenario: An empty list selects nothing, never everything
    Given a file "items.txt" holding "# nothing failed"
    When I run "pubdemo pick --items items.txt"
    Then the exit code is 2
    And stdout is empty
    And stderr mentions "the list items.txt names no item"

  Scenario: A list file that is not there
    When I run "pubdemo pick --items missing.txt"
    Then the exit code is 66

  Scenario: A pattern that matches nothing is a usage error, with a suggestion
    When I run "pubdemo pick --item gamme"
    Then the exit code is 2
    And stderr mentions "no item matches 'gamme'"
    And stderr has a line matching "hint: did you mean 'gamma'?"

  Scenario: No selector is a usage error
    When I run "pubdemo pick"
    Then the exit code is 2
    And stderr mentions "name the items to use"

  Scenario: No selector means all only where the command says so
    When I run "pubdemo pick --all-if-none"
    Then it prints:
      """
      alpha
      beta
      gamma
      """
