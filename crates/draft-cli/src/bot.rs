//! TRK pick policies. Only the precomputed card table is shared between seats.
use crate::trk::{NAMES, Sampler};
use draft_core::{CardId, Draft, SEATS};
use std::{cmp::Reverse, sync::LazyLock};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Policy {
    First,
    Alsa,
    Color,
    Rate,
}

impl Policy {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "first" => Some(Self::First),
            "alsa" => Some(Self::Alsa),
            "alsa-color" => Some(Self::Color),
            "rate" => Some(Self::Rate),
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

// Measured take rates in 1/10000 for picks 1..14 of a round. Picks seen fewer
// than 30 times reuse the latest earlier pick; every card has a first-pick rate.
static TAKE: LazyLock<Vec<[u16; 14]>> = LazyLock::new(|| {
    let mut rows = include_str!("../../../data/trk/pick_rates.tsv").lines();
    let header: Vec<_> = rows.next().unwrap().split('\t').collect();
    assert_eq!(
        header[5..],
        (1..=14).map(|k| format!("p{k}")).collect::<Vec<_>>()
    );
    let rates = NAMES
        .lines()
        .map(|name| {
            let row: Vec<_> = rows.next().unwrap().split('\t').collect();
            assert_eq!(row[0], name);
            let mut take = [0; 14];
            for k in 0..14 {
                take[k] = match row[5 + k] {
                    "" => take[k.checked_sub(1).expect("first-pick rate")],
                    v => (v.parse::<f64>().unwrap() * 10_000.0).round() as u16,
                };
            }
            take
        })
        .collect();
    assert!(rows.next().is_none());
    rates
});

/// Card most often taken at this pick of a round. Ties prefer the lower ALSA, then the lower ID.
pub(crate) fn top_rate(pack: &[CardId], pick: usize) -> usize {
    (0..pack.len())
        .max_by_key(|&i| {
            let id = pack[i] as usize;
            (TAKE[id][pick], Reverse(CARDS[id].alsa), Reverse(id))
        })
        .unwrap()
}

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
        // Reach 13/14 of the original preference after eight picks, rounded
        // to the nearest integer. Pool evidence can still limit each color.
        let phase = (step.min(8) * 13 + 4) / 8;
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
        // ALSA already reflects the demand for gold and hybrid cards.
        let factor = if self.mask.is_power_of_two() {
            factors[self.mask.trailing_zeros() as usize]
        } else {
            16
        };
        self.base * factor
    }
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
        if self.policy == Policy::Rate {
            return top_rate(pack, step % 14);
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
