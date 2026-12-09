Feature: Writing safely
  A command either only reads or writes. Local files it owns: written by default,
  `--check` changes nothing and exits 1 when something would change. Remote state: the
  plan, then a question on a terminal; `--dry-run` stops at the plan, `--yes` skips the
  question, and with no terminal it refuses. Irreversible: `--confirm=NAME`, never
  `--yes` (RULES.md, CLI-07).

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"
    And the program under test is "rsdemo"

  Scenario Outline: With no terminal, a remote write refuses after showing its plan
    When I run "<program> deploy"
    Then the exit code is 77
    And it prints "plan: change thing"
    And stderr has a line matching "hint: pass --yes to go ahead, or --dry-run to see the plan only"
    And the file "deployed.txt" does not exist

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: --dry-run shows the plan and changes nothing
    When I run "<program> deploy <flag>"
    Then it succeeds
    And it prints "plan: change thing"
    And nothing was written

    Examples:
      | program | flag      |
      | pubdemo | --dry-run |
      | pubdemo | -n        |
      | rsdemo  | --dry-run |
      | rsdemo  | -n        |

  Scenario Outline: --yes goes ahead
    When I run "<program> deploy <flag>"
    Then it succeeds
    And it prints "changed thing"
    And the file "deployed.txt" exists

    Examples:
      | program | flag  |
      | pubdemo | --yes |
      | pubdemo | -y    |
      | rsdemo  | --yes |

  Scenario: On a terminal, a yes goes ahead
    When I run "pubdemo deploy" on a terminal, answering "y"
    Then it succeeds
    And stderr mentions "Change thing? [y/N]"
    And the file "deployed.txt" exists

  Scenario: On a terminal, anything but yes stops
    When I run "pubdemo deploy" on a terminal, answering "n"
    Then the exit code is 1
    And stderr mentions "stopped: nothing was changed"
    And the file "deployed.txt" does not exist

  Scenario: --no-input refuses the question even on a terminal
    When I run "pubdemo deploy --no-input" on a terminal, answering "y"
    Then the exit code is 77
    And the file "deployed.txt" does not exist

  Scenario Outline: An irreversible write goes ahead only on its own name
    When I run "<program> remove alpha --confirm=alpha"
    Then it succeeds
    And it prints "removed alpha"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: An irreversible write refuses another name
    When I run "<program> remove alpha --confirm=beta"
    Then the exit code is 2
    And stderr mentions "--confirm names 'beta', but this changes 'alpha'"
    And it does not print "removed"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: --yes is not enough for an irreversible write
    When I run "<program> remove alpha --yes"
    Then the exit code is 2
    And it does not print "removed"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: With no terminal and no --confirm, an irreversible write refuses
    When I run "<program> remove alpha"
    Then the exit code is 77
    And stderr has a line matching "hint: pass --confirm=alpha to go ahead"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario: On a terminal, the name typed out goes ahead
    When I run "pubdemo remove alpha" on a terminal, answering "alpha"
    Then it succeeds
    And it prints "removed alpha"

  Scenario Outline: --check on a local write changes nothing and says no
    When I run "<program> tidy --check"
    Then the exit code is 1
    And it prints "would rewrite tidy.txt"
    And nothing was written

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: A local write writes, and a second run changes nothing
    When I run "<program> tidy"
    And I run "<program> tidy --check"
    Then it succeeds
    And stdout is empty
    And the file "tidy.txt" holds "tidy"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |
