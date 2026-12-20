use crate::{
    bot::{Bots, Policy},
    deck::{Deck, build_deck},
    trk::Sampler,
};
use draft_core::{CardId, Draft, SEATS};
use std::time::Instant;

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

#[derive(Default)]
struct Summary {
    short: u64,
    very_short: u64,
    bodies: u64,
    crowded: u64,
    early: u64,
    alsa: f64,
}
impl Summary {
    fn add(&mut self, d: &Deck) {
        let s = d.stats;
        self.short += u64::from(s.early < 4);
        self.very_short += u64::from(s.early <= 2);
        self.bodies += u64::from((14..=17).contains(&s.creatures));
        self.crowded += u64::from(s.curve[2] > 6);
        self.early += s.early as u64;
        self.alsa += s.mean_alsa();
    }
    fn print(&self, label: &str, n: u64) {
        let div = n as f64;
        println!(
            "{label}: early<4={} early<=2={} creatures14-17={} mv3>6={} avg_early={:.3} avg_ALSA={:.4}",
            self.short,
            self.very_short,
            self.bodies,
            self.crowded,
            self.early as f64 / div,
            self.alsa / div
        );
    }
}

pub fn compare(seed: u64, count: u32) {
    let start = Instant::now();
    let mut packs = Sampler(seed);
    let mut before = Summary::default();
    let mut after = Summary::default();
    let mut built = 0;
    let mut limited = 0u64;
    let mut switched = 0u64;
    let mut changed = 0u64;
    for i in 0..count {
        for pool in pools(&mut packs, seed.wrapping_add(u64::from(i))) {
            if let Some((base, best)) = build_deck(&pool) {
                built += 1;
                before.add(&base);
                after.add(&best);
                if best.stats.early <= 2 && crate::deck::early_available(&pool, best.pair) <= 2 {
                    limited += 1;
                }
                switched += u64::from(base.pair != best.pair);
                changed += u64::from(base.spells != best.spells);
            }
        }
    }
    println!(
        "built={built}/{} changed={changed} switched_pairs={switched} pool_early_le2_in_selected_pair={limited} elapsed={:.3}s",
        u64::from(count) * SEATS as u64,
        start.elapsed().as_secs_f64()
    );
    if built > 0 {
        before.print("alsa", built);
        after.print("curve", built);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::deck::evaluate_deck;

    #[test]
    fn real_pool_curve_and_inventory() {
        let all = pools(&mut Sampler(42), 42);
        let (base, best) = build_deck(&all[0]).unwrap();
        assert_eq!(base.stats.curve, [3, 2, 10, 4, 2, 2]);
        assert_eq!(best.stats.early, 4);
        assert_eq!(best.stats.lands(), [9, 8]);
        for pool in all {
            let (base, best) = build_deck(&pool).unwrap();
            for deck in [base, best] {
                assert_eq!(evaluate_deck(&deck.spells, deck.pair), deck.stats);
                assert_eq!(deck.stats.lands().iter().sum::<i32>(), 17);
                let mut remaining = pool.to_vec();
                for id in deck.spells {
                    let index = remaining.iter().position(|&x| x == id).unwrap();
                    remaining.swap_remove(index);
                }
            }
        }
    }
}
