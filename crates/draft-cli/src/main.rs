mod agent;
mod trk;
use draft_core::{Draft, Packs, SEATS};
use std::{hint::black_box, time::Instant};

fn main() {
    let mut args = std::env::args().skip(1).peekable();
    let mut sampler = None;
    if args.peek().is_some_and(|arg| arg == "trk-agent") {
        args.next();
        let Some(seed) = args
            .next()
            .and_then(|v| v.parse().ok())
            .filter(|_| args.next().is_none())
        else {
            usage()
        };
        if let Err(err) = agent::run(seed, std::io::stdin().lock(), std::io::stdout().lock()) {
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
    eprintln!("Usage: draft-cli [pods] | draft-cli trk <seed> [pods] | draft-cli trk-agent <seed>");
    std::process::exit(2);
}
