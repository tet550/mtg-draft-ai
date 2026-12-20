//! Deterministic TRK construction from completed pools. Scores are in millionths of an ALSA pick.
use crate::{bot::CARDS, trk::NAMES};
use draft_core::CardId;
use std::sync::LazyLock;

const N: usize = 23;
const UNIT: i32 = 1_000_000;
pub const BASICS: [&str; 5] = ["Plains", "Island", "Swamp", "Mountain", "Forest"];
const COLORS: &[u8] = b"WUBRG";
const BANDS: [(i32, i32); 6] = [(0, 3), (4, 7), (4, 6), (3, 5), (1, 3), (0, 2)];

pub(crate) struct Feature {
    pub name: &'static str,
    pub land: bool,
    creature: bool,
    pub mv: usize,
    pub pips: [i32; 5],
    pub power: u8,
    pub legendary: bool,
    pub variable: bool,
}
pub(crate) static INFO: LazyLock<Vec<Feature>> = LazyLock::new(|| {
    let mut rows = include_str!("../../../data/trk/deck.tsv").lines();
    let features = NAMES
        .lines()
        .map(|name| {
            let mut row = rows.next().unwrap().split('\t');
            assert_eq!(row.next(), Some(name));
            let kind = row.next().unwrap();
            let mv = row.next().unwrap().parse().unwrap();
            let cost = row.next().unwrap().as_bytes();
            let power = row.next().unwrap().parse().unwrap();
            let flags = row.next().unwrap();
            Feature {
                power,
                legendary: flags.contains('L'),
                variable: flags.contains('X'),
                name,
                land: kind == "land",
                creature: kind == "creature",
                mv,
                pips: std::array::from_fn(|i| {
                    cost.iter().filter(|&&c| c == COLORS[i]).count() as i32
                }),
            }
        })
        .collect();
    assert!(rows.next().is_none());
    features
});

#[derive(Default, Clone, Copy, Debug, PartialEq, Eq)]
pub struct Stats {
    pub curve: [i32; 6],
    pub creatures: i32,
    pub early: i32,
    pub alsa: i32,
    demand: [i32; 2],
    strict: [i32; 2],
}

impl Stats {
    fn update(&mut self, id: CardId, pair: [usize; 2], delta: i32) {
        let card = &CARDS[id as usize];
        let f = &INFO[id as usize];
        self.alsa += delta * card.alsa;
        self.curve[f.mv.clamp(1, 6) - 1] += delta;
        if f.creature {
            self.creatures += delta;
            if f.mv <= 2 {
                self.early += delta;
            }
        }
        for (slot, c) in pair.into_iter().enumerate() {
            let pips = if card.hybrid && card.mask & (1 << c) != 0 {
                // All TRK hybrids have two hybrid symbols. Either color can pay both.
                if card.mask.count_ones() == 2 && pair.iter().all(|&i| card.mask & (1 << i) != 0) {
                    0
                } else {
                    2
                }
            } else {
                f.pips[c]
            };
            self.demand[slot] += delta * pips;
            if pips >= 2 && f.mv <= 3 {
                self.strict[slot] += delta;
            }
        }
    }

    pub fn lands(&self) -> [i32; 2] {
        let [a, b] = self.demand;
        let left = if a + b == 0 {
            9
        } else if b == 0 {
            17
        } else if a == 0 {
            0
        } else {
            ((17 * a + (a + b) / 2) / (a + b)).clamp(
                7 + i32::from(self.strict[0] > 0),
                10 - i32::from(self.strict[1] > 0),
            )
        };
        [left, 17 - left]
    }

    fn curve_error(&self) -> i32 {
        self.curve
            .iter()
            .zip(BANDS)
            .map(|(&n, (lo, hi))| (n - n.clamp(lo, hi)).pow(2))
            .sum()
    }

    fn score(&self) -> i64 {
        let bodies = (self.creatures - self.creatures.clamp(14, 17)).pow(2);
        let early = (4 - self.early).max(0).pow(2);
        let mana: i32 = self
            .lands()
            .into_iter()
            .zip(self.strict)
            .map(|(n, k)| k * (9 - n).max(0))
            .sum();
        -i64::from(self.alsa)
            - 10_000 * i64::from(35 * self.curve_error() + 55 * bodies + 90 * early + 20 * mana)
    }

    pub fn mean_alsa(&self) -> f64 {
        f64::from(self.alsa) / f64::from(UNIT) / N as f64
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Deck {
    pub pair: [usize; 2],
    pub spells: [CardId; N],
    pub stats: Stats,
}

pub fn evaluate_deck(spells: &[CardId; N], pair: [usize; 2]) -> Stats {
    let mut stats = Stats::default();
    for &id in spells {
        stats.update(id, pair, 1);
    }
    stats
}

impl Deck {
    fn improve(&mut self, bench: &mut [CardId]) {
        loop {
            let mut best = self.stats.score();
            let mut change = None;
            for (i, &out) in self.spells.iter().enumerate() {
                let mut removed = self.stats;
                removed.update(out, self.pair, -1);
                for (j, &incoming) in bench.iter().enumerate() {
                    let mut candidate = removed;
                    candidate.update(incoming, self.pair, 1);
                    let score = candidate.score();
                    if score > best {
                        best = score;
                        change = Some((i, j, candidate));
                    }
                }
            }
            let Some((i, j, stats)) = change else { break };
            std::mem::swap(&mut self.spells[i], &mut bench[j]);
            self.stats = stats;
        }
    }

    pub fn print(&self) {
        let mut cards = self.spells;
        cards.sort_by_key(|&id| (INFO[id as usize].mv, id));
        println!("Deck");
        for group in cards.chunk_by(|a, b| a == b) {
            println!("{} {}", group.len(), INFO[group[0] as usize].name);
        }
        for (color, count) in self.pair.into_iter().zip(self.stats.lands()) {
            if count > 0 {
                println!("{count} {}", BASICS[color]);
            }
        }
    }
}

pub(crate) fn eligible(id: CardId, pair: [usize; 2]) -> bool {
    let mask = (1 << pair[0]) | (1 << pair[1]);
    let c = &CARDS[id as usize];
    !INFO[id as usize].land && (c.mask & !mask == 0 || c.hybrid && c.mask & mask != 0)
}

// Return the ALSA baseline and the best locally improved list across all feasible pairs.
pub fn build_deck(pool: &[CardId; 42]) -> Option<(Deck, Deck)> {
    let mut sorted = *pool;
    sorted.sort_by_key(|&id| CARDS[id as usize].alsa);
    let mut result: Option<(Deck, Deck)> = None;
    for a in 0..5 {
        for b in a + 1..5 {
            let pair = [a, b];
            let mut candidates = [0; 42];
            let mut len = 0;
            for id in sorted {
                if eligible(id, pair) {
                    candidates[len] = id;
                    len += 1;
                }
            }
            if len < N {
                continue;
            }
            let spells = candidates[..N].try_into().unwrap();
            let stats = evaluate_deck(&spells, pair);
            let original = Deck {
                pair,
                spells,
                stats,
            };
            let mut improved = original.clone();
            improved.improve(&mut candidates[N..len]);
            if let Some((base, best)) = &mut result {
                if stats.alsa < base.stats.alsa {
                    *base = original;
                }
                if improved.stats.score() > best.stats.score() {
                    *best = improved;
                }
            } else {
                result = Some((original, improved));
            }
        }
    }
    result
}

pub fn early_available(pool: &[CardId; 42], pair: [usize; 2]) -> usize {
    pool.iter()
        .filter(|&&id| {
            let f = &INFO[id as usize];
            f.creature && f.mv <= 2 && eligible(id, pair)
        })
        .count()
}
#[cfg(test)]
mod tests {
    use super::*;

    fn id(name: &str) -> CardId {
        NAMES.lines().position(|n| n == name).unwrap() as CardId
    }

    #[test]
    fn hybrid_and_land_rules() {
        let worf = id("Worf, Honor-Bound Warrior");
        assert!(eligible(worf, [1, 3]));
        assert!(!eligible(worf, [1, 2]));
        let mut s = Stats::default();
        s.update(worf, [1, 3], 1);
        assert_eq!(s.demand, [0, 2]);
        assert_eq!(s.strict, [0, 1]);
        s.update(worf, [1, 3], -1);
        assert_eq!(s, Stats::default());
        s.update(worf, [0, 3], 1);
        assert_eq!(s.demand, [0, 0]);
        assert!(build_deck(&[id("Mountain"); 42]).is_none());
    }

    #[test]
    fn repeated_cards_and_exactly_23() {
        let mut pool = [id("Island"); 42];
        pool[..N - 1].fill(id("Marooned"));
        assert!(build_deck(&pool).is_none());
        pool[N - 1] = id("Marooned");
        let (base, best) = build_deck(&pool).unwrap();
        assert_eq!(base, best);
        assert_eq!(best.stats.curve, [23, 0, 0, 0, 0, 0]);
        assert_eq!(best.stats.lands(), [0, 17]);
    }
}
