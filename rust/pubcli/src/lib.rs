//! One command-line behaviour for every pub* program (pubcli's RULES.md), on clap.
//!
//! ```no_run
//! use clap::{Arg, ArgMatches, Command};
//! use pubcli::{Audience, Context, Failure, Outcome, Program, Writes};
//!
//! let program = Program::new("pubdemo", "0.1.0", "Show how a pub* program behaves.")
//!     .examples(&["pubdemo greet --name Ada"])
//!     .issues("https://github.com/o/pubdemo/issues")
//!     .audience("greet", &[Audience::Person, Audience::Llm])
//!     .audience("deploy", &[Audience::Person])
//!     .writes("deploy", Writes::Remote);
//! let cmd = Command::new("pubdemo")
//!     .subcommand(Command::new("greet").about("Say hello.").arg(Arg::new("name").long("name").value_name("NAME")))
//!     .subcommand(Command::new("deploy").about("Change remote state."));
//! program.main(cmd, |ctx: &mut Context, m: &ArgMatches| {
//!     ctx.print("hello");
//!     Ok(Outcome::Yes)
//! });
//! ```
//!
//! The program owns the common options (`-q`, `-v`, `-d`, `--no-input`, `--no-color`,
//! `-V/--version`, `-h/--help`, `--describe`), the exit codes, printing a failure once, last,
//! with its hint (from the module, the project's pubrules.json and the user's config), the
//! redaction of everything it writes to stderr, and a panic as exit 70 with an issue link.
//! Ctrl-C is left to the operating system: the process ends by SIGINT, which the shell
//! reports as 130, with no output.

#![forbid(unsafe_code)]

use std::ffi::OsString;
use std::io::{BufRead, IsTerminal, Write as _};
use std::path::{Path, PathBuf};

use clap::{Arg, ArgAction, ArgMatches, Command};
use serde_json::{Value, json};

/// The exit codes (RULES.md, CLI-03): (code, name).
pub const CODES: &[(u8, &str)] = &[
    (0, "ok"),
    (1, "no"),
    (2, "usage"),
    (65, "data"),
    (66, "no-input"),
    (69, "unavailable"),
    (70, "bug"),
    (75, "retry"),
    (77, "no-permission"),
    (78, "config"),
    (130, "interrupted"),
];

/// The short flags a program may define, each with the one long flag it pairs with (CLI-06).
pub const RESERVED_SHORT: &[(char, &str)] = &[
    ('h', "help"),
    ('q', "quiet"),
    ('v', "verbose"),
    ('V', "version"),
    ('d', "debug"),
    ('n', "dry-run"),
    ('y', "yes"),
    ('o', "output"),
];

/// The name of an exit code, or "unknown".
pub fn code_name(code: u8) -> &'static str {
    CODES
        .iter()
        .find(|(c, _)| *c == code)
        .map_or("unknown", |(_, n)| n)
}

/// A kind of failure; a module picks a kind, never a number (B1).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    No,
    Usage,
    BadData,
    NoInput,
    Unavailable,
    Bug,
    Retry,
    Denied,
    Config,
}

impl Kind {
    pub fn code(self) -> u8 {
        match self {
            Kind::No => 1,
            Kind::Usage => 2,
            Kind::BadData => 65,
            Kind::NoInput => 66,
            Kind::Unavailable => 69,
            Kind::Bug => 70,
            Kind::Retry => 75,
            Kind::Denied => 77,
            Kind::Config => 78,
        }
    }
}

/// What a command returns when it ends without success.
#[derive(Clone, Debug)]
pub struct Failure {
    pub kind: Kind,
    pub message: String,
    pub hint: Option<String>,
    /// Refused by a guard (confirm, secret): keeps its code even after a plan was printed.
    guard: bool,
}

macro_rules! kinds {
    ($($fn:ident => $kind:ident),* $(,)?) => {
        impl Failure {
            $(pub fn $fn(message: impl Into<String>) -> Self {
                Failure { kind: Kind::$kind, message: message.into(), hint: None, guard: false }
            })*
        }
    };
}

kinds!(no => No, usage => Usage, bad_data => BadData, no_input => NoInput, unavailable => Unavailable,
       bug => Bug, retry => Retry, denied => Denied, config => Config);

impl Failure {
    pub fn hint(mut self, hint: impl Into<String>) -> Self {
        self.hint = Some(hint.into());
        self
    }

    fn guarded(mut self) -> Self {
        self.guard = true;
        self
    }
}

/// How a command that wrote its result ends: 0 or 1.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Outcome {
    Yes,
    No,
}

/// What a command writes (CLI-07).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Writes {
    /// Files it owns: gets `--check`.
    Local,
    /// Remote state: gets `-n/--dry-run` and `-y/--yes`.
    Remote,
    /// Irreversible: gets `-n/--dry-run` and `--confirm=NAME`, NAME the metavar given.
    Severe(&'static str),
}

impl Writes {
    fn word(self) -> &'static str {
        match self {
            Writes::Local => "local",
            Writes::Remote => "remote",
            Writes::Severe(_) => "severe",
        }
    }
}

/// Who a command is for (CLI-02).
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Audience {
    /// Somebody at their keyboard.
    Person,
    /// An LLM working for a person.
    Llm,
    /// CI, a service or another program, and nobody else: left out of the help.
    Machine,
}

impl Audience {
    fn word(self) -> &'static str {
        match self {
            Audience::Person => "person",
            Audience::Llm => "llm",
            Audience::Machine => "machine",
        }
    }
}

// ---------------------------------------------------------------- redaction (B4)

const MASK: &str = "[redacted]";
const QUERY_NAMES: &[&str] = &[
    "access_token",
    "token",
    "sig",
    "signature",
    "password",
    "secret",
    "key",
    "x-amz-signature",
];

fn secret_name(name: &str) -> bool {
    ["_TOKEN", "_SECRET", "_PASSWORD", "_KEY"]
        .iter()
        .any(|s| name.ends_with(s))
        || name.starts_with("BWS_")
        || name == "GH_TOKEN"
        || name == "GITHUB_TOKEN"
}

fn ends_value(c: char) -> bool {
    c.is_whitespace() || matches!(c, '&' | '#' | '\'' | '"' | ',' | '}')
}

fn mask_after(text: &str, at: usize) -> (String, usize) {
    let rest = &text[at..];
    let len = rest.find(ends_value).unwrap_or(rest.len());
    (MASK.to_string(), at + len)
}

/// The one redaction filter: credential query parameters, Authorization headers, and the
/// value of any variable whose name says it is a secret (`*_TOKEN`, `*_SECRET`,
/// `*_PASSWORD`, `*_KEY`, `BWS_*`).
pub fn redact(text: &str) -> String {
    let lower = text.to_ascii_lowercase();
    let mut out = String::with_capacity(text.len());
    let mut i = 0;
    while i < text.len() {
        let mut matched = false;
        let c = text[i..].chars().next().unwrap_or(' ');
        if (c == '?' || c == '&') && i + 1 < text.len() {
            for name in QUERY_NAMES {
                let key = format!("{name}=");
                if lower[i + 1..].starts_with(&key) {
                    let start = i + 1 + key.len();
                    out.push_str(&text[i..start]);
                    let (m, end) = mask_after(text, start);
                    out.push_str(&m);
                    i = end;
                    matched = true;
                    break;
                }
            }
        }
        if !matched && lower[i..].starts_with("authorization") {
            let mut j = i + "authorization".len();
            let bytes = text.as_bytes();
            while j < text.len() && bytes[j] == b' ' {
                j += 1;
            }
            if j < text.len() && (bytes[j] == b':' || bytes[j] == b'=') {
                j += 1;
                while j < text.len() && bytes[j] == b' ' {
                    j += 1;
                }
                for scheme in ["bearer ", "token ", "basic "] {
                    if lower[j..].starts_with(scheme) {
                        j += scheme.len();
                        break;
                    }
                }
                out.push_str(&text[i..j]);
                let (m, end) = mask_after(text, j);
                out.push_str(&m);
                i = end;
                matched = true;
            }
        }
        if !matched {
            out.push(c);
            i += c.len_utf8();
        }
    }
    let mut values: Vec<String> = std::env::vars()
        .filter(|(k, v)| secret_name(k) && v.len() >= 4)
        .map(|(_, v)| v)
        .collect();
    values.sort_by_key(|v| std::cmp::Reverse(v.len()));
    for v in values {
        out = out.replace(&v, MASK);
    }
    out
}

// ---------------------------------------------------------------- hints (CLI-04, B3)

/// Plain text: every control character becomes a space, runs of spaces one.
pub fn clean(text: &str) -> String {
    text.chars()
        .map(|c| if c.is_control() { ' ' } else { c })
        .collect::<String>()
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
}

fn project_messages(start: &Path) -> Vec<(String, String)> {
    let mut dir = Some(start);
    while let Some(d) = dir {
        let candidate = d.join("pubrules.json");
        if candidate.is_file() {
            let Ok(text) = std::fs::read_to_string(&candidate) else {
                return vec![];
            };
            let Ok(value) = serde_json::from_str::<Value>(&text) else {
                return vec![];
            };
            return value
                .get("cli")
                .and_then(|c| c.get("messages"))
                .and_then(Value::as_object)
                .map(|m| {
                    m.iter()
                        .filter_map(|(k, v)| {
                            v.as_str().map(|s| (k.trim().to_string(), s.to_string()))
                        })
                        .collect()
                })
                .unwrap_or_default();
        }
        if d.join(".git").exists() {
            return vec![];
        }
        dir = d.parent();
    }
    vec![]
}

fn user_config() -> PathBuf {
    match std::env::var_os("XDG_CONFIG_HOME").filter(|v| !v.is_empty()) {
        Some(base) => PathBuf::from(base),
        None => PathBuf::from(std::env::var_os("HOME").unwrap_or_default()).join(".config"),
    }
    .join("pub")
    .join("config.toml")
}

/// The `[messages]` table of the user's config.toml: `"KEY" = "text"` lines (basic strings).
fn user_messages() -> Vec<(String, String)> {
    let Ok(text) = std::fs::read_to_string(user_config()) else {
        return vec![];
    };
    let mut inside = false;
    let mut out = vec![];
    for line in text.lines() {
        let line = line.trim();
        if line.starts_with('[') {
            inside = line == "[messages]";
            continue;
        }
        if !inside || line.is_empty() || line.starts_with('#') {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else {
            continue;
        };
        let unquote = |s: &str| {
            let s = s.trim();
            (s.len() >= 2 && s.starts_with('"') && s.ends_with('"'))
                .then(|| s[1..s.len() - 1].replace("\\\"", "\""))
        };
        if let (Some(k), Some(v)) = (
            unquote(k).or_else(|| Some(k.trim().to_string())),
            unquote(v),
        ) {
            out.push((k, v));
        }
    }
    out
}

/// The hint for a failure with `code` in `command`: most specific key first
/// (`COMMAND/CODE`, then `CODE`), the later source winning (module, project, user).
pub fn choose_hint(
    code: u8,
    command: &str,
    raised: Option<&str>,
    module: &[(String, String)],
) -> Option<String> {
    let mut layers: Vec<Vec<(String, String)>> = vec![module.to_vec()];
    if let Some(r) = raised {
        layers[0].push((format!("{command}/{code}"), r.to_string()));
    }
    layers.push(
        std::env::current_dir()
            .map(|d| project_messages(&d))
            .unwrap_or_default(),
    );
    layers.push(user_messages());
    for key in [format!("{command}/{code}"), code.to_string()] {
        for layer in layers.iter().rev() {
            if let Some((_, v)) = layer
                .iter()
                .rev()
                .find(|(k, v)| *k == key && !clean(v).is_empty())
            {
                return Some(clean(v));
            }
        }
    }
    None
}

// ---------------------------------------------------------------- the program

/// One pub* program's command line.
pub struct Program {
    name: &'static str,
    version: &'static str,
    summary: &'static str,
    examples: Vec<String>,
    hints: Vec<(String, String)>,
    variables: Vec<(String, String)>,
    docs: Option<String>,
    issues: Option<String>,
    writes: Vec<(String, Writes)>,
    audience: Vec<(String, Vec<Audience>)>,
}

const COMMON_VARIABLES: &[(&str, &str)] = &[
    (
        "PUB_VERBOSITY",
        "quiet, normal, verbose or debug; -q, -v and -d win over it",
    ),
    ("NO_COLOR", "no colour when set"),
    ("FORCE_COLOR", "colour even when stdout is not a terminal"),
];
const COMMON_IDS: &[&str] = &[
    "quiet", "verbose", "debug", "no-input", "no-color", "describe",
];

impl Program {
    pub fn new(name: &'static str, version: &'static str, summary: &'static str) -> Self {
        Program {
            name,
            version,
            summary,
            examples: vec![],
            hints: vec![],
            variables: vec![],
            docs: None,
            issues: None,
            writes: vec![],
            audience: vec![],
        }
    }
    pub fn examples(mut self, examples: &[&str]) -> Self {
        self.examples = examples.iter().map(|s| s.to_string()).collect();
        self
    }
    /// A default hint: key `CODE` or `COMMAND/CODE`.
    pub fn hint(mut self, key: &str, text: &str) -> Self {
        self.hints.push((key.to_string(), text.to_string()));
        self
    }
    pub fn variable(mut self, name: &str, help: &str) -> Self {
        self.variables.push((name.to_string(), help.to_string()));
        self
    }
    pub fn docs(mut self, url: &str) -> Self {
        self.docs = Some(url.to_string());
        self
    }
    pub fn issues(mut self, url: &str) -> Self {
        self.issues = Some(url.to_string());
        self
    }
    /// Declare what the command at `path` (words, space-separated) writes.
    pub fn writes(mut self, path: &str, kind: Writes) -> Self {
        self.writes.push((path.to_string(), kind));
        self
    }

    /// Declare who the command at `path` is for: a person, an LLM or both, or a machine
    /// alone, which leaves it out of the help and not out of `--describe`.
    pub fn audience(mut self, path: &str, who: &[Audience]) -> Self {
        assert!(
            who.len() < 2 || !who.contains(&Audience::Machine),
            "command {path:?} is for a machine only, or for a person or an LLM, not both"
        );
        self.audience.push((path.to_string(), who.to_vec()));
        self
    }

    /// Who the command at `path` is for, or, of a group, whoever its commands are for.
    fn audience_of(&self, path: &str) -> Vec<&'static str> {
        let inside = format!("{path} ");
        [Audience::Person, Audience::Llm, Audience::Machine]
            .into_iter()
            .filter(|a| {
                self.audience
                    .iter()
                    .any(|(p, who)| (p == path || p.starts_with(&inside)) && who.contains(a))
            })
            .map(Audience::word)
            .collect()
    }

    fn all_variables(&self) -> Vec<(String, String)> {
        let mut v = self.variables.clone();
        v.extend(
            COMMON_VARIABLES
                .iter()
                .map(|(a, b)| (a.to_string(), b.to_string())),
        );
        v
    }

    /// The command with the common options, the write flags and the help layout added.
    pub fn build(&self, cmd: Command) -> Command {
        let mut about = self.summary.to_string();
        if !self.examples.is_empty() {
            about.push_str("\n\nExamples:\n");
            about.push_str(
                &self
                    .examples
                    .iter()
                    .map(|e| format!("  {e}"))
                    .collect::<Vec<_>>()
                    .join("\n"),
            );
        }
        let mut after = vec!["Environment:".to_string()];
        after.extend(
            self.all_variables()
                .iter()
                .map(|(k, v)| format!("  {k:<16} {v}")),
        );
        if let Some(d) = &self.docs {
            after.push(format!("Docs: {d}"));
        }
        if let Some(i) = &self.issues {
            after.push(format!("Issues: {i}"));
        }
        let flag = |id: &'static str, long: &'static str, help: &'static str| {
            Arg::new(id)
                .long(long)
                .action(ArgAction::SetTrue)
                .global(true)
                .help(help)
        };
        let mut cmd = cmd
            .name(self.name)
            .bin_name(self.name)
            .version(self.version)
            .about(about)
            .after_help(after.join("\n"))
            .subcommand_required(false)
            .infer_long_args(false)
            .infer_subcommands(false)
            .arg(flag("quiet", "quiet", "Print errors only").short('q'))
            .arg(
                Arg::new("verbose")
                    .short('v')
                    .long("verbose")
                    .action(ArgAction::Count)
                    .global(true)
                    .help("Say more; -vv adds the calls made through integrations"),
            )
            .arg(flag("debug", "debug", "Print everything").short('d'))
            .arg(flag(
                "no-input",
                "no-input",
                "Never prompt; fail where a prompt was needed",
            ))
            .arg(flag("no-color", "no-color", "No colour"))
            .arg(
                Arg::new("describe")
                    .long("describe")
                    .action(ArgAction::SetTrue)
                    .help("Print the program's commands and options as JSON and exit"),
            );
        cmd = require_groups(cmd);
        for (path, kind) in &self.writes {
            let words: Vec<&str> = path.split_whitespace().collect();
            cmd = with_writes(cmd, &words, *kind);
        }
        cmd = self.hide_machine(cmd, "");
        cmd
    }

    /// Leave each machine command, and each group of nothing else, out of the help.
    fn hide_machine(&self, cmd: Command, prefix: &str) -> Command {
        let names: Vec<String> = cmd
            .get_subcommands()
            .map(|s| s.get_name().to_string())
            .collect();
        names.into_iter().fold(cmd, |cmd, name| {
            let path = format!("{prefix}{name}");
            let machine = self.audience_of(&path) == ["machine"];
            cmd.mut_subcommand(&name, |s| {
                self.hide_machine(s, &format!("{path} ")).hide(machine)
            })
        })
    }

    /// Run `cmd` on `args` (the first being the program's name), and return the exit code.
    pub fn run<I, T, F>(&self, cmd: Command, args: I, f: F) -> i32
    where
        I: IntoIterator<Item = T>,
        T: Into<OsString> + Clone,
        F: FnOnce(&mut Context, &ArgMatches) -> Result<Outcome, Failure>,
    {
        let mut cmd = self.build(cmd);
        self.panic_hook(std::env::args().skip(1).collect());
        let matches = match cmd.try_get_matches_from_mut(args) {
            Ok(m) => m,
            Err(e) => return self.parse_error(e),
        };
        if matches.get_flag("describe") {
            println!(
                "{}",
                serde_json::to_string_pretty(&self.describe(&mut cmd)).unwrap_or_default()
            );
            return 0;
        }
        let (path, leaf) = leaf_of(&matches);
        if path.is_empty() {
            let usage = cmd.render_usage().to_string();
            eprintln!("{usage}");
            return self.fail(
                None,
                "",
                2,
                "name a command",
                Some(&format!("run `{} --help` for help", self.name)),
            );
        }
        let json = leaf
            .try_get_one::<bool>("json")
            .ok()
            .flatten()
            .copied()
            .unwrap_or(false);
        let mut ctx = match Context::new(self.name, &path, &matches) {
            Ok(c) => c,
            Err(fail) => {
                return self.fail(
                    None,
                    &path,
                    fail.kind.code(),
                    &fail.message,
                    fail.hint.as_deref(),
                );
            }
        };
        ctx.json = json;
        let result = f(&mut ctx, leaf);
        let _ = std::io::stdout().flush();
        match result {
            Ok(Outcome::Yes) => 0,
            Ok(Outcome::No) => 1,
            Err(fail) => {
                let mut code = fail.kind.code();
                if ctx.wrote_result && code >= 64 && !fail.guard {
                    code = 1; // a result was written: its own items say what was unknown (B2)
                }
                self.fail(Some(&ctx), &path, code, &fail.message, fail.hint.as_deref())
            }
        }
    }

    /// Run with the process's arguments and exit with the code.
    pub fn main<F>(self, cmd: Command, f: F) -> !
    where
        F: FnOnce(&mut Context, &ArgMatches) -> Result<Outcome, Failure>,
    {
        let code = self.run(cmd, std::env::args_os(), f);
        std::process::exit(code)
    }

    fn fail(
        &self,
        ctx: Option<&Context>,
        command: &str,
        code: u8,
        message: &str,
        hint: Option<&str>,
    ) -> i32 {
        let chosen = choose_hint(code, command, hint, &self.hints);
        let mut err = std::io::stderr().lock();
        let _ = writeln!(
            err,
            "{}",
            redact(&format!("{}: {}", self.name, clean(message)))
        );
        if let Some(h) = &chosen {
            let _ = writeln!(err, "{}", redact(&format!("hint: {h}")));
        }
        if ctx.is_some_and(|c| c.json) {
            let doc = json!({"schema": "pubcli.error/1", "error": {"code": code, "name": code_name(code),
                "message": redact(message), "hint": chosen.as_deref().map(redact)}});
            let _ = writeln!(err, "{doc}");
        }
        i32::from(code)
    }

    fn parse_error(&self, e: clap::Error) -> i32 {
        use clap::error::ErrorKind;
        match e.kind() {
            ErrorKind::DisplayHelp | ErrorKind::DisplayVersion => {
                let _ = e.print();
                0
            }
            _ => {
                let text = e.render().to_string();
                let text = text.strip_prefix("error: ").unwrap_or(&text);
                let mut err = std::io::stderr().lock();
                let _ = write!(err, "{}", redact(&format!("{}: {}", self.name, text)));
                if let Some(h) = choose_hint(2, "", None, &self.hints) {
                    let _ = writeln!(err, "hint: {}", redact(&h));
                }
                2
            }
        }
    }

    fn panic_hook(&self, argv: Vec<String>) {
        let name = self.name;
        let version = self.version;
        let issues = self.issues.clone();
        let hints = self.hints.clone();
        std::panic::set_hook(Box::new(move |info| {
            let what = info
                .payload()
                .downcast_ref::<&str>()
                .map(|s| s.to_string())
                .or_else(|| info.payload().downcast_ref::<String>().cloned())
                .unwrap_or_else(|| "panic".to_string());
            let message = format!("unexpected error: {what}");
            let hint = match &issues {
                Some(url) => {
                    let body = format!(
                        "Version: {name} {version}\nCommand: {name} {}\nError: {}\n",
                        redact(&argv.join(" ")),
                        redact(&message)
                    );
                    format!(
                        "this is a bug in {name}; please report it: {}/new?title={}&body={}",
                        url.trim_end_matches('/'),
                        encode(&format!("{name} {version}: panic")),
                        encode(&body)
                    )
                }
                None => "this is a bug".to_string(),
            };
            let chosen = choose_hint(70, "", Some(&hint), &hints);
            eprintln!("{}", redact(&format!("{name}: {}", clean(&message))));
            if let Some(h) = chosen {
                eprintln!("{}", redact(&format!("hint: {h}")));
            }
            std::process::exit(70);
        }));
    }

    /// `--describe` (B6): the same `pubcli.describe/1` document the Python library prints.
    pub fn describe(&self, cmd: &mut Command) -> Value {
        cmd.build();
        let top_options: Vec<Value> = cmd
            .get_arguments()
            .filter(|a| !a.is_positional())
            .map(option_json)
            .collect();
        let variables: Vec<Value> = self
            .all_variables()
            .iter()
            .map(|(k, v)| json!({"name": k, "help": v}))
            .collect();
        json!({
            "schema": "pubcli.describe/1",
            "program": self.name,
            "version": self.version,
            "summary": self.summary,
            "options": top_options,
            "variables": variables,
            "exit_codes": CODES.iter().map(|(c, n)| json!({"code": c, "name": n})).collect::<Vec<_>>(),
            "commands": self.describe_commands(cmd, &[]),
        })
    }

    fn describe_commands(&self, cmd: &Command, prefix: &[&str]) -> Vec<Value> {
        let mut out = vec![];
        let mut subs: Vec<&Command> = cmd
            .get_subcommands()
            .filter(|s| s.get_name() != "help")
            .collect();
        subs.sort_by_key(|s| s.get_name().to_string());
        for sub in subs {
            let mut words = prefix.to_vec();
            words.push(sub.get_name());
            let path = words.join(" ");
            let writes = self
                .writes
                .iter()
                .find(|(p, _)| *p == path)
                .map(|(_, k)| k.word());
            let own = |a: &&Arg| {
                !a.is_global_set()
                    && !COMMON_IDS.contains(&a.get_id().as_str())
                    && a.get_id() != "help"
            };
            let options: Vec<Value> = sub
                .get_arguments()
                .filter(own)
                .filter(|a| !a.is_positional())
                .map(option_json)
                .collect();
            let operands: Vec<Value> = sub
                .get_arguments()
                .filter(|a| a.is_positional())
                .map(|a| {
                    let metavar = a.get_value_names().and_then(|v| v.first()).map_or_else(|| a.get_id().as_str().to_uppercase(), |s| s.to_string());
                    json!({"name": a.get_id().as_str(), "metavar": metavar, "optional": !a.is_required_set(),
                           "repeatable": matches!(a.get_action(), ArgAction::Append), "help": a.get_help().map(|h| h.to_string()).unwrap_or_default()})
                })
                .collect();
            let json_flag = sub.get_arguments().any(|a| a.get_long() == Some("json"));
            out.push(json!({
                "name": sub.get_name(), "path": path,
                "help": sub.get_about().map(|h| h.to_string()).unwrap_or_default(),
                "for": self.audience_of(&path),
                "writes": writes.map_or(Value::Bool(false), |w| Value::String(w.to_string())),
                "json": json_flag, "options": options, "operands": operands, "variables": [],
                "examples": [], "commands": self.describe_commands(sub, &words),
            }));
        }
        out
    }
}

fn option_json(a: &Arg) -> Value {
    let mut flags = vec![];
    if let Some(s) = a.get_short() {
        flags.push(format!("-{s}"));
    }
    if let Some(l) = a.get_long() {
        flags.push(format!("--{l}"));
    }
    let takes = a.get_action().takes_values();
    let metavar = if takes {
        a.get_value_names()
            .and_then(|v| v.first())
            .map(|s| Value::String(s.to_string()))
            .unwrap_or(Value::Null)
    } else {
        Value::Null
    };
    json!({"flags": flags, "metavar": metavar, "takes_value": takes,
           "repeatable": matches!(a.get_action(), ArgAction::Append | ArgAction::Count),
           "required": a.is_required_set(), "help": a.get_help().map(|h| h.to_string()).unwrap_or_default()})
}

fn with_writes(cmd: Command, words: &[&str], kind: Writes) -> Command {
    match words {
        [] => cmd,
        [last] => cmd.mut_subcommand(*last, |sub| {
            let sub = match kind {
                Writes::Local => sub.arg(
                    Arg::new("check")
                        .long("check")
                        .action(ArgAction::SetTrue)
                        .help("Change nothing; exit 1 if something would change"),
                ),
                Writes::Remote | Writes::Severe(_) => sub.arg(
                    Arg::new("dry-run")
                        .short('n')
                        .long("dry-run")
                        .action(ArgAction::SetTrue)
                        .help("Show what would change, and change nothing"),
                ),
            };
            match kind {
                Writes::Remote => sub.arg(
                    Arg::new("yes")
                        .short('y')
                        .long("yes")
                        .action(ArgAction::SetTrue)
                        .help("Go ahead without asking"),
                ),
                Writes::Severe(what) => sub.arg(
                    Arg::new("confirm")
                        .long("confirm")
                        .value_name(what)
                        .help("Go ahead: the thing this changes, typed out"),
                ),
                Writes::Local => sub,
            }
        }),
        [first, rest @ ..] => cmd.mut_subcommand(*first, |sub| with_writes(sub, rest, kind)),
    }
}

/// A command that holds commands needs one of them (a usage error, exit 2, without).
fn require_groups(cmd: Command) -> Command {
    let names: Vec<String> = cmd
        .get_subcommands()
        .map(|s| s.get_name().to_string())
        .collect();
    let mut cmd = cmd;
    for name in names {
        cmd = cmd.mut_subcommand(&name, |s| {
            let group = s.has_subcommands();
            let s = require_groups(s);
            if group {
                s.subcommand_required(true)
            } else {
                s
            }
        });
    }
    cmd
}

fn leaf_of(m: &ArgMatches) -> (String, &ArgMatches) {
    let mut words = vec![];
    let mut leaf = m;
    while let Some((name, sub)) = leaf.subcommand() {
        words.push(name.to_string());
        leaf = sub;
    }
    (words.join(" "), leaf)
}

fn encode(s: &str) -> String {
    let mut out = String::new();
    for b in s.bytes() {
        if b.is_ascii_alphanumeric() || matches!(b, b'-' | b'_' | b'.' | b'~') {
            out.push(b as char);
        } else {
            out.push_str(&format!("%{b:02X}"));
        }
    }
    out
}

// ---------------------------------------------------------------- the context

/// What a command gets: verbosity, whether it may prompt, and how to print.
pub struct Context {
    pub program: &'static str,
    pub command: String,
    /// 0 quiet, 1 normal, 2 verbose, 3 -vv, 4 debug.
    pub verbosity: u8,
    pub interactive: bool,
    pub color: bool,
    pub json: bool,
    pub wrote_result: bool,
    dry_run: bool,
    yes: bool,
    confirm: Option<String>,
}

impl Context {
    fn new(program: &'static str, command: &str, m: &ArgMatches) -> Result<Self, Failure> {
        let (_, leaf) = leaf_of(m);
        let flag = |id: &str| {
            leaf.try_get_one::<bool>(id)
                .ok()
                .flatten()
                .copied()
                .unwrap_or(false)
        };
        let quiet = flag("quiet");
        let verbose = leaf
            .try_get_one::<u8>("verbose")
            .ok()
            .flatten()
            .copied()
            .unwrap_or(0);
        let debug = flag("debug");
        if quiet && (verbose > 0 || debug) {
            return Err(Failure::usage("-q cannot go with -v or -d"));
        }
        let verbosity = if debug {
            4
        } else if verbose > 0 {
            (1 + verbose).min(3)
        } else if quiet {
            0
        } else {
            match std::env::var("PUB_VERBOSITY").unwrap_or_default().trim() {
                "" | "normal" => 1,
                "quiet" => 0,
                "verbose" => 2,
                "debug" => 4,
                other => {
                    return Err(Failure::config(format!(
                        "PUB_VERBOSITY is {other:?}; it is one of quiet, normal, verbose, debug"
                    )));
                }
            }
        };
        let interactive =
            !flag("no-input") && std::io::stdin().is_terminal() && std::io::stderr().is_terminal();
        let color = if flag("no-color")
            || std::env::var_os("NO_COLOR").is_some_and(|v| !v.is_empty())
        {
            false
        } else if std::env::var("FORCE_COLOR").is_ok_and(|v| !v.is_empty() && v != "0") {
            true
        } else {
            std::io::stdout().is_terminal() && std::env::var("TERM").map_or(true, |t| t != "dumb")
        };
        Ok(Context {
            program,
            command: command.to_string(),
            verbosity,
            interactive,
            color,
            json: false,
            wrote_result: false,
            dry_run: flag("dry-run"),
            yes: flag("yes"),
            confirm: leaf
                .try_get_one::<String>("confirm")
                .ok()
                .flatten()
                .cloned(),
        })
    }

    fn say(&self, level: u8, message: &str) {
        if self.verbosity >= level {
            eprintln!("{}", redact(message));
        }
    }
    pub fn info(&self, message: &str) {
        self.say(1, message);
    }
    pub fn warn(&self, message: &str) {
        self.say(1, &format!("{}: warning: {message}", self.program));
    }
    pub fn verbose(&self, message: &str) {
        self.say(2, message);
    }
    pub fn trace(&self, message: &str) {
        self.say(3, message);
    }
    pub fn debug(&self, message: &str) {
        self.say(4, message);
    }

    /// One piece of the result, on stdout.
    pub fn print(&mut self, text: &str) {
        self.wrote_result = true;
        println!("{text}");
    }

    /// The result as one JSON document, with `"schema": "TOOL.COMMAND/N"`.
    pub fn emit_json(&mut self, doc: Value, version: u32) {
        let schema = format!(
            "{}.{}/{version}",
            self.program,
            self.command
                .split_whitespace()
                .collect::<Vec<_>>()
                .join(".")
        );
        let mut doc = doc;
        if let Value::Object(map) = &mut doc {
            map.insert("schema".to_string(), Value::String(schema));
        }
        self.print(&serde_json::to_string_pretty(&doc).unwrap_or_default());
    }

    pub fn dry_run(&self) -> bool {
        self.dry_run
    }

    /// Before a remote write, once its plan is shown: false on --dry-run, true on --yes or a
    /// yes typed on a terminal; otherwise a failure.
    pub fn confirm(&self, question: &str) -> Result<bool, Failure> {
        if self.dry_run {
            self.info("dry run: nothing was changed");
            return Ok(false);
        }
        if self.yes {
            return Ok(true);
        }
        if !self.interactive {
            return Err(Failure::denied(format!(
                "{question} needs an answer, and there is no terminal to ask on"
            ))
            .hint("pass --yes to go ahead, or --dry-run to see the plan only")
            .guarded());
        }
        eprint!("{question} [y/N] ");
        let mut answer = String::new();
        let _ = std::io::stdin().lock().read_line(&mut answer);
        if matches!(answer.trim().to_lowercase().as_str(), "y" | "yes") {
            Ok(true)
        } else {
            Err(Failure::no("stopped: nothing was changed"))
        }
    }

    /// Before a severe write: --confirm must name exactly `name`. --yes is never enough.
    pub fn confirm_name(&self, name: &str) -> Result<bool, Failure> {
        if self.dry_run {
            self.info("dry run: nothing was changed");
            return Ok(false);
        }
        match &self.confirm {
            Some(given) if given == name => Ok(true),
            Some(given) => Err(Failure::usage(format!(
                "--confirm names '{given}', but this changes '{name}'"
            ))),
            None if !self.interactive => Err(Failure::denied(
                "this cannot be undone, and there is no terminal to confirm it on",
            )
            .hint(format!("pass --confirm={name} to go ahead"))
            .guarded()),
            None => {
                eprint!("This cannot be undone. Type {name} to go ahead: ");
                let mut answer = String::new();
                let _ = std::io::stdin().lock().read_line(&mut answer);
                if answer.trim() == name {
                    Ok(true)
                } else {
                    Err(Failure::no("stopped: nothing was changed"))
                }
            }
        }
    }

    /// A secret from a file or the variable CI sets; never a flag's value. (A hidden prompt
    /// needs the terminal's echo off, which this crate does not do yet: on a terminal it asks
    /// for the file or variable too.)
    pub fn secret(
        &self,
        what: &str,
        variable: Option<&str>,
        file: Option<&Path>,
    ) -> Result<String, Failure> {
        if let Some(f) = file {
            return std::fs::read_to_string(f)
                .map(|s| s.trim().to_string())
                .map_err(|_| {
                    Failure::no_input(format!("the file {} does not exist", f.display()))
                });
        }
        if let Some(v) = variable
            .and_then(|v| std::env::var(v).ok())
            .filter(|v| !v.is_empty())
        {
            return Ok(v);
        }
        Err(Failure::denied(format!("{what} is needed"))
            .hint(match variable {
                Some(v) => format!("set {v}, or give it in a file"),
                None => "give it in a file".to_string(),
            })
            .guarded())
    }
}
