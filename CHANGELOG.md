# Changelog

## 0.1.0

- RULES.md: the pub* command-line rules CLI-01..14, the exit-code table (0, 1, 2,
  65-78, 130) and the top-level names under `pub`.
- The Python library: `Program` on argparse, failure kinds, the hint hook (module,
  pubrules.json `cli.messages`, the user's config), one verbosity setting, the
  redaction filter, write guards (`--check`, `--dry-run`/`--yes`, `--confirm=NAME`),
  `select()`, Ctrl-C, `--describe`.
- The Rust crate `pubcli` on clap, with the same behaviour and `--describe` document.
- `pubcli check` and `pubcli codes`; pubrules.json's `cli` block, version 1.
