//! rsdemo: a program built with the pubcli crate, for pubcli's suite to run and check.

use std::path::PathBuf;

use clap::{Arg, ArgAction, ArgMatches, Command};
use pubcli::{Audience, Context, Failure, Outcome, Program, Writes};
use serde_json::json;

fn main() {
    let program = Program::new(
        "rsdemo",
        "4.5.6",
        "Show how a pub* program in Rust behaves.",
    )
    .examples(&["rsdemo greet --name Ada"])
    .issues("https://github.com/Sustenaut/rsdemo/issues")
    .hint(
        "78",
        "run `pub rules sync` to rewrite pubrules.json's blocks",
    )
    .writes("deploy", Writes::Remote)
    .writes("remove", Writes::Severe("THING"))
    .writes("tidy", Writes::Local)
    .audience("greet", &[Audience::Person, Audience::Llm])
    .audience("fail", &[Audience::Person, Audience::Llm])
    .audience("partial", &[Audience::Person, Audience::Llm])
    .audience("talk", &[Audience::Person, Audience::Llm])
    .audience("deploy", &[Audience::Person])
    .audience("remove", &[Audience::Person])
    .audience("tidy", &[Audience::Person, Audience::Llm])
    .audience("key show", &[Audience::Person, Audience::Llm])
    .audience("record", &[Audience::Machine])
    .audience("hook run", &[Audience::Machine])
    .audience("mixed run", &[Audience::Machine])
    .audience("mixed show", &[Audience::Person]);
    let cmd = Command::new("rsdemo")
        .subcommand(
            Command::new("greet")
                .about("Say hello.")
                .arg(
                    Arg::new("name")
                        .long("name")
                        .value_name("NAME")
                        .default_value("world")
                        .help("Who to greet"),
                )
                .arg(
                    Arg::new("json")
                        .long("json")
                        .action(ArgAction::SetTrue)
                        .help("Print the result as JSON"),
                ),
        )
        .subcommand(
            Command::new("fail")
                .about("End with a failure of the kind named.")
                .arg(
                    Arg::new("kind").required(true).help(
                        "no, usage, bad-data, no-input, unavailable, retry, denied, config, bug",
                    ),
                )
                .arg(
                    Arg::new("json")
                        .long("json")
                        .action(ArgAction::SetTrue)
                        .help("Print the result as JSON"),
                ),
        )
        .subcommand(Command::new("partial").about("Write a result, then fail to reach a service."))
        .subcommand(Command::new("talk").about("Say something at each level of verbosity."))
        .subcommand(Command::new("deploy").about("Change remote state, after showing the plan."))
        .subcommand(
            Command::new("remove")
                .about("Remove a thing for good.")
                .arg(Arg::new("thing").required(true).help("The thing to remove")),
        )
        .subcommand(Command::new("tidy").about("Rewrite tidy.txt, which this program owns."))
        .subcommand(
            Command::new("key")
                .about("Keys.")
                .subcommand(Command::new("show").about("Show the key.")),
        )
        .subcommand(Command::new("record").about("Write CI's record of a run."))
        .subcommand(
            Command::new("hook")
                .about("What a service calls.")
                .subcommand(Command::new("run").about("Run the hook.")),
        )
        .subcommand(
            Command::new("mixed")
                .about("What a service and a person call.")
                .subcommand(Command::new("run").about("Run it."))
                .subcommand(Command::new("show").about("Show it.")),
        );
    program.main(cmd, run)
}

fn run(ctx: &mut Context, m: &ArgMatches) -> Result<Outcome, Failure> {
    match ctx.command.as_str() {
        "greet" => {
            let name = m.get_one::<String>("name").cloned().unwrap_or_default();
            if ctx.json {
                ctx.emit_json(json!({"greeting": format!("hello {name}")}), 1);
            } else {
                ctx.print(&format!("hello {name}"));
            }
            Ok(Outcome::Yes)
        }
        "fail" => {
            let kind = m.get_one::<String>("kind").cloned().unwrap_or_default();
            let message = format!("failing as {kind}");
            Err(match kind.as_str() {
                "no" => Failure::no(message),
                "usage" => Failure::usage(message),
                "bad-data" => Failure::bad_data(message),
                "no-input" => Failure::no_input(message),
                "unavailable" => Failure::unavailable(message),
                "retry" => Failure::retry(message),
                "denied" => Failure::denied(message),
                "config" => Failure::config(message),
                _ => panic!("the frobnicator broke"),
            })
        }
        "partial" => {
            ctx.print("checked: alpha");
            Err(Failure::unavailable("beta could not be reached"))
        }
        "talk" => {
            ctx.info("normal line");
            ctx.verbose("verbose line");
            ctx.trace("GET https://api.example/x?token=abc123secret&page=2 Authorization: Bearer abc123secret");
            ctx.debug("debug line");
            ctx.print("done");
            Ok(Outcome::Yes)
        }
        "deploy" => {
            ctx.print("plan: change thing");
            if ctx.confirm("Change thing?")? {
                std::fs::write("deployed.txt", "changed\n")
                    .map_err(|e| Failure::unavailable(e.to_string()))?;
                ctx.print("changed thing");
            }
            Ok(Outcome::Yes)
        }
        "remove" => {
            let thing = m.get_one::<String>("thing").cloned().unwrap_or_default();
            ctx.print(&format!("plan: remove {thing}"));
            if ctx.confirm_name(&thing)? {
                ctx.print(&format!("removed {thing}"));
            }
            Ok(Outcome::Yes)
        }
        "tidy" => {
            let path = PathBuf::from("tidy.txt");
            if std::fs::read_to_string(&path).is_ok_and(|t| t == "tidy\n") {
                return Ok(Outcome::Yes);
            }
            if m.get_flag("check") {
                ctx.print("would rewrite tidy.txt");
                return Ok(Outcome::No);
            }
            std::fs::write(&path, "tidy\n").map_err(|e| Failure::unavailable(e.to_string()))?;
            ctx.print("rewrote tidy.txt");
            Ok(Outcome::Yes)
        }
        "key show" => {
            ctx.print("key 1");
            Ok(Outcome::Yes)
        }
        "record" => {
            ctx.print("recorded");
            Ok(Outcome::Yes)
        }
        "hook run" | "mixed run" => {
            ctx.print("ran");
            Ok(Outcome::Yes)
        }
        other => Err(Failure::usage(format!("name a command under {other}"))),
    }
}
