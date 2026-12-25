mod agent;
mod bot;
mod curve_index;
mod deck;
mod maximize;
mod report;
mod tempo;
mod trk;
use bot::{Bots, Policy};
use draft_core::{Draft, SEATS};
use std::{hint::black_box, time::Instant};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    let (search, args) = match args.as_slice() {
        [cmd, "--search", s, ..]
            if matches!(
                *cmd,
                "trk-max" | "trk-max-eval" | "trk-max-pick" | "trk-max-compare" | "trk-max-audit"
            ) =>
        {
            let search = maximize::Search::parse(s).unwrap_or_else(|| usage());
            let mut args = args;
            args.drain(1..3);
            (search, args)
        }
        _ => (maximize::Search::Curve, args),
    };
    let result = match args.as_slice() {
        ["trk-curve-table"] => {
            use std::io::Write;
            std::io::stdout()
                .write_all(maximize::curve::TABLE)
                .map_err(|e| e.to_string())
        }
        [
            cmd @ ("trk-max-compare" | "trk-max-audit"),
            seed,
            pods,
            rest @ ..,
        ] if rest.len() <= 1 => {
            maximize::compare(
                num(seed),
                positive(pods),
                samples(rest),
                search,
                *cmd == "trk-max-audit",
            );
            Ok(())
        }
        ["trk", seed] => {
            trk::preview(num(seed));
            Ok(())
        }
        ["trk-best", seed] => {
            maximize::best(num(seed));
            Ok(())
        }
        ["trk-best-csv", seed, pods] => {
            maximize::best_table(num(seed), positive(pods));
            Ok(())
        }
        ["trk-bot", seed, pods, rest @ ..] if rest.len() <= 1 => {
            bench(num(seed), num(pods), policy(rest));
            Ok(())
        }
        ["trk-agent", seed, rest @ ..] if rest.len() <= 1 => agent::run(
            num(seed),
            policy(rest),
            std::io::stdin().lock(),
            std::io::stdout().lock(),
        )
        .map_err(|e| e.to_string()),
        ["trk-deck", seed, seat] => {
            let seat: usize = num(seat);
            if seat >= SEATS {
                usage()
            }
            report::example(num(seed), seat);
            Ok(())
        }
        ["trk-tempo", seed, trials] => tempo::run(num(seed), positive(trials)),
        ["trk-max", seed, rest @ ..] if rest.len() <= 1 => {
            maximize::run(search, num(seed), 1, samples(rest), false);
            Ok(())
        }
        ["trk-max-eval", seed, pods, rest @ ..] if rest.len() <= 1 => {
            maximize::run(search, num(seed), positive(pods), samples(rest), true);
            Ok(())
        }
        ["trk-max-pick", seed, rest @ ..] if rest.len() <= 1 => {
            maximize::recommend(search, num(seed), samples(rest), std::io::stdin().lock())
        }
        _ => usage(),
    };
    if let Err(e) = result {
        eprintln!("{e}");
        std::process::exit(1);
    }
}

fn bench(seed: u64, count: u32, policy: Policy) {
    let mut packs = trk::Sampler(seed);
    let start = Instant::now();
    for i in 0..count {
        let mut draft = Draft::new(packs.pod());
        let mut bots = Bots::new(seed.wrapping_add(u64::from(i)), policy);
        while !draft.finished() {
            black_box(bots.advance(&mut draft, None));
        }
    }
    let elapsed = start.elapsed().as_secs_f64();
    println!(
        "TRK {policy:?}: {count} pods in {elapsed:.4}s ({:.0} pods/s)",
        f64::from(count) / elapsed
    );
}

fn num<T: std::str::FromStr>(s: &str) -> T {
    s.parse().unwrap_or_else(|_| usage())
}

fn positive(s: &str) -> u32 {
    Some(num(s)).filter(|&n| n > 0).unwrap_or_else(|| usage())
}

fn policy(rest: &[&str]) -> Policy {
    Policy::parse(rest.first().unwrap_or(&"alsa-color")).unwrap_or_else(|| usage())
}

fn samples(rest: &[&str]) -> usize {
    Some(rest.first().map_or(8, |s| num(s)))
        .filter(|n| (1..=128).contains(n))
        .unwrap_or_else(|| usage())
}

fn usage() -> ! {
    eprintln!(
        "Usage: draft-cli trk <seed> | trk-bot <seed> <pods> [policy] | trk-agent <seed> [policy] | trk-deck <seed> <seat> | trk-tempo <seed> <trials> | trk-max <seed> [samples] | trk-max-eval <seed> <pods> [samples] | trk-max-pick <seed> [samples] | trk-curve-table | trk-max-audit <seed> <pods> [samples] | trk-max-compare <seed> <pods> [samples] | trk-best <seed> | trk-best-csv <seed> <pods>\ntrk-max commands accept --search legacy|ranked|swap|local|curve before seed (default curve)\npolicy: alsa-color (default), alsa, first, rate\nsamples: 1..128 (default 8)"
    );
    std::process::exit(2);
}
