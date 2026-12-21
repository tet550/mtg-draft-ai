//! TRK pick policies. Only the precomputed card table is shared between seats.
use crate::trk::{NAMES, Sampler};
use draft_core::{CardId, Draft, SEATS};
use std::sync::LazyLock;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Policy {
    First,
    Alsa,
    Color,
}

impl Policy {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "first" => Some(Self::First),
            "alsa" => Some(Self::Alsa),
            "alsa-color" => Some(Self::Color),
            _ => None,
        }
    }
}

pub(crate) struct Card {
    pub alsa: i32,
    base: usize,
    credit: u16,
    pub mask: u8,
    pub hybrid: bool,
}

pub(crate) static CARDS: LazyLock<Vec<Card>> = LazyLock::new(|| {
    let mut rows = include_str!("../../../data/trk/alsa.tsv").lines();
    let cards = NAMES
        .lines()
        .map(|name| {
            let mut row = rows.next().unwrap().split('\t');
            assert_eq!(row.next(), Some(name));
            let alsa: f64 = row.next().unwrap().parse().unwrap();
            assert!((1.0..=14.0).contains(&alsa));
            assert!(row.next().unwrap().parse::<usize>().unwrap() > 0);
            let mask = row.next().unwrap().parse::<u8>().unwrap();
            assert!(mask < 32);
            let hybrid = match row.next().unwrap() {
                "0" => false,
                "1" => true,
                _ => panic!("invalid hybrid flag"),
            };
            Card {
                alsa: (alsa * 1_000_000.0).round() as i32,
                base: (1_000_000.0 * (-0.8 * (alsa - 1.0)).exp()).round() as usize,
                credit: (10.0 - alsa).round().max(1.0) as u16,
                mask,
                hybrid,
            }
        })
        .collect();
    assert!(rows.next().is_none());
    cards
});

#[derive(Default)]
struct Pool([u16; 5]);

impl Pool {
    fn add(&mut self, card: &Card) {
        let mut bits = card.mask;
        while bits != 0 {
            let i = bits.trailing_zeros() as usize;
            self.0[i] += (2 * card.credit) / card.mask.count_ones() as u16;
            bits &= bits - 1;
        }
    }

    // Rank colors by accumulated credit. Ties have equal value.
    fn factors(&self, step: usize) -> [usize; 5] {
        let mut best = 0;
        let mut second = 0;
        for value in self.0 {
            second = second.max(best.min(value));
            best = best.max(value);
        }
        let phase = step.min(14);
        self.0.map(|value| {
            if value > 0 && value >= second {
                let gain = if value == best { 48 } else { 32 };
                16 + gain * phase.min(value as usize) / 14
            } else if second > 0 {
                16 - phase.min((second - value) as usize)
            } else {
                16
            }
        })
    }
}

impl Card {
    fn weight(&self, factors: &[usize; 5]) -> usize {
        if self.mask == 0 {
            return self.base * 16;
        }
        let mut bits = self.mask;
        let mut fit = if self.hybrid { 0 } else { usize::MAX };
        while bits != 0 {
            let factor = factors[bits.trailing_zeros() as usize];
            fit = if self.hybrid {
                fit.max(factor)
            } else {
                fit.min(factor)
            };
            bits &= bits - 1;
        }
        self.base * fit
    }
}

/// Exact per-copy sampling weights, conditioned only on the visible pool.
pub fn replay_weights(pool: &[CardId], pack: &[CardId]) -> (Vec<usize>, Vec<usize>) {
    let mut state = Pool::default();
    for &id in pool {
        state.add(&CARDS[id as usize]);
    }
    let factors = state.factors(pool.len());
    let weights = |f: &[usize; 5]| {
        pack.iter()
            .map(|&id| CARDS[id as usize].weight(f))
            .collect()
    };
    (weights(&[16; 5]), weights(&factors))
}

pub struct Bots {
    policy: Policy,
    pools: [Pool; SEATS],
    rng: [Sampler; SEATS],
    cards: &'static [Card],
}

impl Bots {
    pub fn new(seed: u64, policy: Policy) -> Self {
        Self {
            policy,
            pools: Default::default(),
            cards: &CARDS,
            rng: std::array::from_fn(|s| {
                Sampler(seed ^ (s as u64 + 1).wrapping_mul(0xd1b54a32d192ed03))
            }),
        }
    }

    fn choose(&mut self, seat: usize, pack: &[CardId], step: usize) -> usize {
        if self.policy == Policy::First || pack.len() == 1 {
            return 0;
        }
        let factors = if self.policy == Policy::Color {
            self.pools[seat].factors(step)
        } else {
            [16; 5]
        };
        let mut cumulative = [0; 14];
        let mut total = 0;
        for (i, &id) in pack.iter().enumerate() {
            total += self.cards[id as usize].weight(&factors);
            cumulative[i] = total;
        }
        let ticket = self.rng[seat].index(total);
        cumulative[..pack.len()].partition_point(|&end| end <= ticket)
    }

    pub fn advance(&mut self, draft: &mut Draft<14>, seat_zero: Option<usize>) -> [CardId; SEATS] {
        let choices = std::array::from_fn(|seat| {
            if seat == 0
                && let Some(index) = seat_zero
            {
                return index;
            }
            self.choose(seat, draft.pack(seat).unwrap(), draft.step())
        });
        let picked = draft.advance(choices).expect("validated indices");
        if self.policy == Policy::Color {
            for (pool, id) in self.pools.iter_mut().zip(picked) {
                pool.add(&self.cards[id as usize]);
            }
        }
        picked
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn color_commitment_and_costs() {
        let pool = Pool([80, 60, 10, 0, 0]);
        assert_eq!(pool.factors(0), [16; 5]);
        let factors = pool.factors(14);
        assert_eq!(factors, [64, 48, 2, 2, 2]);
        let mut card = Card {
            alsa: 1_000_000,
            base: 1,
            credit: 6,
            mask: 5,
            hybrid: false,
        };
        assert_eq!(card.weight(&factors), 2);
        card.hybrid = true;
        assert_eq!(card.weight(&factors), 64);
        card.mask = 0;
        assert_eq!(card.weight(&factors), 16);
        assert_eq!(Pool([50, 0, 0, 0, 0]).factors(14)[1], 16);
    }

    #[test]
    fn seed_and_agent_override() {
        let packs = Sampler(42).pod();
        let mut a = Draft::new(packs);
        let mut b = Draft::new(packs);
        let mut left = Bots::new(17, Policy::Color);
        let mut right = Bots::new(17, Policy::Color);
        while !a.finished() {
            let picked = left.advance(&mut a, None);
            let index = b
                .pack(0)
                .unwrap()
                .iter()
                .position(|&id| id == picked[0])
                .unwrap();
            assert_eq!(right.advance(&mut b, Some(index)), picked);
        }
    }
}

#[cfg(test)]
mod comparison {
    use super::*;
    #[test]
    fn top_two_share_increases() {
        let mut sampler = Sampler(42);
        let mut totals = [(0u64, 0u64); 2];
        for seed in 42..1042 {
            let packs = sampler.pod();
            for (policy, (top, all)) in [Policy::Alsa, Policy::Color].into_iter().zip(&mut totals) {
                let mut draft = Draft::new(packs);
                let mut bots = Bots::new(seed, policy);
                let mut counts = [[0u64; 5]; SEATS];
                while !draft.finished() {
                    for (seat, id) in counts.iter_mut().zip(bots.advance(&mut draft, None)) {
                        let mask = CARDS[id as usize].mask;
                        if mask.is_power_of_two() {
                            seat[mask.trailing_zeros() as usize] += 1;
                        }
                    }
                }
                for mut seat in counts {
                    seat.sort_unstable();
                    *top += seat[3] + seat[4];
                    *all += seat.iter().sum::<u64>();
                }
            }
        }
        let shares = totals.map(|(top, all)| top as f64 / all as f64);
        println!("Top two share of monocolor picks (alsa, alsa-color): {shares:?}");
        assert!(shares[1] > shares[0]);
    }
}
