Feature: The command line
  The parser library parses; no abbreviations; typos get a suggestion and never run;
  both `--x VAL` and `--x=VAL`; help leads with examples (RULES.md, CLI-01, -02, -06, -11).

  Background:
    Given a scratch directory
    And the program under test is "pubdemo"
    And the program under test is "rsdemo"

  Scenario Outline: The version, long and short
    When I run "<program> <flag>"
    Then it succeeds
    And it prints:
      """
      <program> <version>
      """

    Examples:
      | program | flag      | version |
      | pubdemo | --version | 1.2.3   |
      | pubdemo | -V        | 1.2.3   |
      | rsdemo  | --version | 4.5.6   |
      | rsdemo  | -V        | 4.5.6   |

  Scenario Outline: An unknown command is a usage error with a suggestion
    When I run "<program> gret"
    Then the exit code is 2
    And stdout is empty
    And stderr mentions "<suggestion>"

    Examples:
      | program | suggestion             |
      | pubdemo | did you mean 'greet'?  |
      | rsdemo  | a similar subcommand exists: 'greet' |

  Scenario Outline: An abbreviated option is refused, with the option it may mean
    When I run "<program> greet --nam Ada"
    Then the exit code is 2
    And stdout is empty
    And stderr mentions "<suggestion>"

    Examples:
      | program | suggestion                             |
      | pubdemo | did you mean --name?                   |
      | rsdemo  | a similar argument exists: '--name'    |

  Scenario Outline: An option takes its value either way
    When I run "<program> greet <words>"
    Then it prints "hello Ada"

    Examples:
      | program | words       |
      | pubdemo | --name Ada  |
      | pubdemo | --name=Ada  |
      | rsdemo  | --name Ada  |
      | rsdemo  | --name=Ada  |

  Scenario Outline: Common options go before or after the command
    When I run "<program> <words>"
    Then stderr mentions "verbose line"

    Examples:
      | program | words      |
      | pubdemo | -v talk    |
      | pubdemo | talk -v    |
      | rsdemo  | -v talk    |
      | rsdemo  | talk -v    |

  Scenario: Help leads with examples and ends with the variables and links
    When I run "pubdemo --help"
    Then it succeeds
    And it prints a line matching "  pubdemo greet --name Ada"
    And it prints a line matching "  PUBDEMO_TOKEN    the token `token` reads"
    And it prints a line matching "issues: https://github.com/Sustenaut/pubdemo/issues"

  Scenario Outline: Help wins over everything else on the line
    When I run "<program> greet --name Ada -h"
    Then it succeeds
    And it prints "Say hello."

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: A missing operand prints the usage to stderr
    When I run "<program> remove"
    Then the exit code is 2
    And stdout is empty
    And stderr mentions "sage:"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: No command, or a group without its command, is a usage error
    When I run "<program> <words>"
    Then the exit code is 2
    And stdout is empty

    Examples:
      | program | words |
      | pubdemo |       |
      | pubdemo | key   |
      | rsdemo  |       |
      | rsdemo  | key   |

  Scenario Outline: A group's command runs
    When I run "<program> key show"
    Then it prints "key 1"

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: --describe prints the program as JSON
    When I run "<program> --describe"
    Then it succeeds
    And the JSON it prints has "schema" equal to "pubcli.describe/1"
    And the JSON it prints has "program" equal to "<program>"
    And the JSON it prints has "commands.<deploy>.name" equal to "deploy"
    And the JSON it prints has "commands.<deploy>.writes" equal to "remote"
    And the JSON it prints has "commands.<greet>.writes" equal to "false"
    And the JSON it prints has "commands.<greet>.json" equal to "true"

    Examples:
      | program | deploy | greet |
      | pubdemo | 2      | 4     |
      | rsdemo  | 0      | 2     |

  Scenario Outline: --describe says who each command is for
    A group is for whoever its commands are for.
    When I run "<program> --describe"
    Then the JSON it prints has "commands.<deploy>.for.0" equal to "person"
    And the JSON it prints has "commands.<greet>.for.0" equal to "person"
    And the JSON it prints has "commands.<greet>.for.1" equal to "llm"
    And the JSON it prints has "commands.<hook>.name" equal to "hook"
    And the JSON it prints has "commands.<hook>.for.0" equal to "machine"

    Examples:
      | program | deploy | greet | hook |
      | pubdemo | 2      | 4     | 5    |
      | rsdemo  | 0      | 2     | 3    |

  Scenario Outline: A machine's command is not in the help, and still runs
    When I run "<program> --help"
    Then it prints "Say hello."
    And it does not print "Write CI's record of a run."
    And it does not print "What a service calls."
    And it prints "What a service and a person call."
    When I run "<program> <words>"
    Then it succeeds
    And it prints "<said>"

    Examples:
      | program | words    | said     |
      | pubdemo | record   | recorded |
      | pubdemo | hook run | ran      |
      | rsdemo  | record   | recorded |
      | rsdemo  | hook run | ran      |

  Scenario Outline: A group with one command for a person is in the help, and its machine's command isn't
    When I run "<program> mixed --help"
    Then it prints "Show it."
    And it does not print "Run it."

    Examples:
      | program |
      | pubdemo |
      | rsdemo  |

  Scenario Outline: A command for nobody we know stops its program loading
    When a program defines a command for "<who>"
    Then it is refused, saying "<why>"

    Examples:
      | who             | why                                    |
      | robot           | is for 'robot', not one of person, llm |
      | person, machine | is for a machine only, or for a person |

  Scenario Outline: A module's option that breaks a flag rule stops it loading
    When a program defines the option "<flags>"
    Then it is refused, saying "<why>"

    Examples:
      | flags          | why                                   |
      | -x, --extra    | short flag -x is not one of           |
      | -f, --force    | short flag -f is reserved             |
      | -a, --all      | short flag -a is reserved             |
      | -n, --name     | short flag -n means --dry-run only    |
      | --Bad_Name     | option --Bad_Name is not --kebab-case |
      | -q             | has no long --kebab-case form         |

  Scenario: An option that keeps the rules loads
    When a program defines the option "-o, --output"
    Then it is not refused

  Scenario: A command name that is not kebab-case stops it loading
    When a program defines the command "Bad_Name"
    Then it is refused, saying "is not kebab-case"

  Scenario: A severe command must say what --confirm takes
    When a program defines a severe command with nothing to confirm
    Then it is refused, saying "names what --confirm takes"
