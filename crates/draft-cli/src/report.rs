use crate::{
    bot::{Bots, Policy},
    deck::build_deck,
    trk::Sampler,
};
use draft_core::{CardId, Draft, SEATS};

fn pools(packs: &mut Sampler, seed: u64) -> [[CardId; 42]; SEATS] {
    let mut draft = Draft::new(packs.pod());
    let mut bots = Bots::new(seed, Policy::Color);
    let mut pools = [[0; 42]; SEATS];
    for step in 0..42 {
        for (pool, id) in pools.iter_mut().zip(bots.advance(&mut draft, None)) {
            pool[step] = id;
        }
    }
    pools
}

pub fn example(seed: u64, seat: usize) {
    let pool = pools(&mut Sampler(seed), seed)[seat];
    let Some((base, best)) = build_deck(&pool) else {
        eprintln!("Fewer than 23 spells in every two-color pair");
        std::process::exit(1)
    };
    for (label, d) in [("alsa", base), ("curve", best)] {
        let s = d.stats;
        println!(
            "{label} curve={:?} creatures={} early={} ALSA={:.4}",
            s.curve,
            s.creatures,
            s.early,
            s.mean_alsa()
        );
        d.print();
        println!();
    }
}
