use draft_core::{Draft, Packs, SEATS};
use std::{hint::black_box, time::Instant};

fn main() {
    let mut args = std::env::args().skip(1);
    let Some(count) = args
        .next()
        .unwrap_or_else(|| "10000".into())
        .parse::<u32>()
        .ok()
        .filter(|&n| n > 0 && args.next().is_none())
    else {
        eprintln!("Usage: draft-cli [positive number of pods]");
        std::process::exit(2);
    };
    let packs: Packs<14> = std::array::from_fn(|r| {
        std::array::from_fn(|s| std::array::from_fn(|i| ((r * SEATS + s) * 14 + i) as u16))
    });
    let start = Instant::now();
    for _ in 0..count {
        let mut draft = Draft::new(black_box(packs));
        while !draft.finished() {
            let picks = draft.advance(black_box([0; SEATS])).unwrap();
            black_box(picks);
        }
    }
    let elapsed = start.elapsed().as_secs_f64();
    println!(
        "synthetic 8x3x14, first-slot picks: {count} pods in {elapsed:.4}s ({:.0} pods/s)",
        f64::from(count) / elapsed
    );
}
