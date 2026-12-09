Feature: Ctrl-C
  Ctrl-C stops at once, cleans up, says so, and exits 130 with no traceback
  (RULES.md, CLI-12).

  Scenario: Interrupted, a command cleans up and exits 130
    Given a scratch directory
    And the program under test is "pubdemo"
    When I run "pubdemo wait" and press Ctrl-C once it says "waiting"
    Then the exit code is 130
    And stderr mentions "pubdemo: interrupted; cleaning up (press Ctrl-C again to skip)"
    And stderr has a line matching "pubdemo: interrupted"
    And stderr does not mention "Traceback"
    And the file "cleaned.txt" holds "cleaned"
