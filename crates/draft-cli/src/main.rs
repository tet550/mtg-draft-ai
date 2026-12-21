mod agent;
mod bot;
mod combat;
mod deck;
mod maximize;
mod report;
mod tempo;
use bot::{Bots, Policy};
mod trk;
use draft_core::{Draft, Packs, SEATS};
use std::{hint::black_box, time::Instant};

fn main() {
    let mut args = std::env::args().skip(1).peekable();
    if args.peek().is_some_and(|s| s == "trk-audit") {
        args.next();
        let timing = args.peek().is_some_and(|s| s == "--timing");
        if timing {
            args.next();
        }
        let picks = !timing && args.peek().is_some_and(|s| s == "--swaps");
        if picks {
            args.next();
        }
        let seed = args
            .next()
            .and_then(|s| s.parse().ok())
            .unwrap_or_else(|| usage());
        let pods = args
            .next()
            .and_then(|s| s.parse().ok())
            .filter(|&x| x > 0)
            .unwrap_or_else(|| usage());
        let samples = args
            .next()
            .unwrap_or_else(|| "8".into())
            .parse()
            .ok()
            .filter(|v| (1..=128).contains(v))
            .unwrap_or_else(|| usage());
        if args.next().is_some() {
            usage()
        }
        if timing {
            return maximize::timing::run(seed, pods, samples);
        }
        maximize::audit::run(seed, pods, samples, picks);
        return;
    }
    if args.peek().is_some_and(|s| s == "trk-wheel") {
        args.next();
        if args.next().is_some() {
            usage()
        }
        if let Err(e) = bot::wheel(std::io::stdin().lock(), std::io::stdout().lock()) {
            eprintln!("{e}");
            std::process::exit(1)
        }
        return;
    }
    if args.peek().is_some_and(|s| {
        matches!(
            s.as_str(),
            "trk-open-eval" | "trk-max" | "trk-max-eval" | "trk-max-pick" | "trk-compare-pick"
        )
    }) {
        let mode = args.next().unwrap();
        let bench = mode == "trk-max-eval" || mode == "trk-open-eval";
        let method = match args.peek().map(String::as_str) {
            Some("--lookahead") => {
                args.next();
                maximize::Scoring::Lookahead
            }
            Some("--open") => {
                args.next();
                maximize::Scoring::Open
            }
            Some("--calibrated-half") => {
                args.next();
                maximize::Scoring::Half
            }
            Some("--calibrated") => {
                args.next();
                maximize::Scoring::Calibrated
            }
            Some("--residual") => {
                args.next();
                maximize::Scoring::Residual
            }
            Some("--shrink") => {
                args.next();
                maximize::Scoring::Shrunk
            }
            Some("--common") => {
                args.next();
                maximize::Scoring::Common
            }
            _ => maximize::Scoring::Original,
        };
        let seed = args
            .next()
            .and_then(|s| s.parse().ok())
            .unwrap_or_else(|| usage());
        let pods = if bench {
            args.next()
                .and_then(|s| s.parse::<u32>().ok())
                .filter(|n| *n > 0)
                .unwrap_or_else(|| usage())
        } else {
            1
        };
        let samples = args
            .next()
            .unwrap_or_else(|| "8".into())
            .parse::<usize>()
            .ok()
            .filter(|n| (1..=128).contains(n))
            .unwrap_or_else(|| usage());
        if args.next().is_some() {
            usage()
        }
        if mode == "trk-open-eval" {
            if !matches!(
                method,
                maximize::Scoring::Original | maximize::Scoring::Lookahead
            ) {
                usage()
            }
            return maximize::compare_open(
                seed,
                pods,
                samples,
                method == maximize::Scoring::Lookahead,
            );
        }
        if mode == "trk-compare-pick" && method != maximize::Scoring::Original {
            usage()
        }
        if mode == "trk-max-pick" || mode == "trk-compare-pick" {
            if let Err(e) = maximize::recommend(
                method,
                seed,
                samples,
                mode == "trk-compare-pick",
                std::io::stdin().lock(),
            ) {
                eprintln!("{e}");
                std::process::exit(1)
            }
            return;
        }
        return maximize::run(method, seed, pods, samples, bench);
    }
    if args
        .peek()
        .is_some_and(|s| s == "trk-tempo" || s == "trk-combat")
    {
        let combat = args.next().unwrap() == "trk-combat";
        let seed = args
            .next()
            .and_then(|s| s.parse().ok())
            .unwrap_or_else(|| usage());
        let trials = args
            .next()
            .and_then(|s| s.parse::<u32>().ok())
            .filter(|n| *n > 0 && args.next().is_none())
            .unwrap_or_else(|| usage());
        if let Err(e) = tempo::run(seed, trials, combat) {
            eprintln!("{e}");
            std::process::exit(1)
        }
        return;
    }
    if matches!(
        args.peek().map(String::as_str),
        Some("trk-deck" | "trk-eval")
    ) {
        let example = args.next().unwrap() == "trk-deck";
        let seed = args
            .next()
            .and_then(|s| s.parse().ok())
            .unwrap_or_else(|| usage());
        let value = args
            .next()
            .and_then(|s| s.parse::<u32>().ok())
            .filter(|_| args.next().is_none())
            .unwrap_or_else(|| usage());
        return match (example, value) {
            (true, n) if (n as usize) < SEATS => report::example(seed, n as usize),
            (false, n) if n > 0 => report::compare(seed, n),
            _ => usage(),
        };
    }
    let mut sampler = None;
    if args
        .peek()
        .is_some_and(|arg| arg == "trk-agent" || arg == "trk-bot")
    {
        let bench = args.next().unwrap() == "trk-bot";
        let seed = args
            .next()
            .and_then(|v| v.parse::<u64>().ok())
            .unwrap_or_else(|| usage());
        let count = if bench {
            args.next()
                .and_then(|v| v.parse::<u32>().ok())
                .filter(|&n| n > 0)
                .unwrap_or_else(|| usage())
        } else {
            0
        };
        let policy = Policy::parse(&args.next().unwrap_or_else(|| "alsa-color".into()))
            .unwrap_or_else(|| usage());
        if args.next().is_some() {
            usage()
        }
        if bench {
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
            return;
        }
        if let Err(err) = agent::run(
            seed,
            policy,
            std::io::stdin().lock(),
            std::io::stdout().lock(),
        ) {
            eprintln!("{err}");
            std::process::exit(1);
        }
        return;
    }
    if args.peek().is_some_and(|arg| arg == "trk") {
        args.next();
        let Some(seed) = args.next().and_then(|s| s.parse::<u64>().ok()) else {
            usage()
        };
        if args.peek().is_none() {
            return trk::preview(seed);
        }
        sampler = Some(trk::Sampler(seed));
    }
    let label = if sampler.is_some() {
        "TRK"
    } else {
        "synthetic"
    };
    let Some(count) = args
        .next()
        .unwrap_or_else(|| "10000".into())
        .parse::<u32>()
        .ok()
        .filter(|&n| n > 0 && args.next().is_none())
    else {
        usage()
    };
    let packs: Packs<14> = std::array::from_fn(|r| {
        std::array::from_fn(|s| std::array::from_fn(|i| ((r * SEATS + s) * 14 + i) as u16))
    });
    let start = Instant::now();
    for _ in 0..count {
        let mut draft = Draft::new(black_box(match &mut sampler {
            Some(s) => s.pod(),
            None => packs,
        }));
        while !draft.finished() {
            let picks = draft.advance(black_box([0; SEATS])).unwrap();
            black_box(picks);
        }
    }
    let elapsed = start.elapsed().as_secs_f64();
    println!(
        "{label} 8x3x14, first-slot picks: {count} pods in {elapsed:.4}s ({:.0} pods/s)",
        f64::from(count) / elapsed
    );
}

fn usage() -> ! {
    eprintln!(
        "Usage: draft-cli trk-open-eval [--lookahead] <seed> <pods> [samples] | draft-cli trk-audit [--swaps|--timing] <seed> <pods> [samples] | draft-cli trk-wheel | draft-cli trk-compare-pick <seed> [samples] | draft-cli trk-max-pick [--common|--shrink|--residual|--calibrated|--calibrated-half|--open|--lookahead] <seed> [samples] | draft-cli trk-max [--common|--shrink|--residual|--calibrated|--calibrated-half|--open|--lookahead] <seed> [samples] | draft-cli trk-max-eval [--common|--shrink|--residual|--calibrated|--calibrated-half|--open|--lookahead] <seed> <pods> [samples] | draft-cli trk-combat <seed> <trials> | draft-cli trk-tempo <seed> <trials> | draft-cli trk-deck <seed> <seat> | draft-cli trk-eval <seed> <pods> | draft-cli [pods] | draft-cli trk <seed> [pods] | draft-cli trk-agent <seed> [policy] | draft-cli trk-bot <seed> <pods> [policy]\npolicy: alsa-color (default), alsa, first"
    );
    std::process::exit(2);
}
