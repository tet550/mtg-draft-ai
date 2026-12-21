//! Retrospective optimization only. Never used by the live pick policy.
use super::*;

const METHOD: Scoring = Scoring::Calibrated;
const EPS: f64 = 1e-10;

struct Search {
    pair: usize,
    plan: usize,
    // Each group contains identical copies and their cumulative contributions.
    groups: Vec<(CardId, Vec<f64>)>,
    upper: Vec<[f64; 24]>,
    spells: [CardId; 23],
}

impl Search {
    fn new(pair: usize, plan: usize, ids: &[CardId]) -> Self {
        let model = &*RESIDUAL;
        let scale = model.groups[pair * (P + 1) + plan][1];
        let mut groups = Vec::new();
        for copies in ids.chunk_by(|a, b| a == b) {
            let id = copies[0];
            let c = &model.cards[id as usize];
            let mut sums = vec![0.];
            for i in 0..copies.len().min(23) {
                let k = i.min(3);
                sums.push(sums[i] + scale * (c[plan] + c[P + 1 + k]) / 23. + c[P + 5 + k]);
            }
            groups.push((id, sums));
        }
        let mut upper = vec![[f64::NEG_INFINITY; 24]; groups.len() + 1];
        upper[groups.len()][0] = 0.;
        for (i, (_, sums)) in groups.iter().enumerate().rev() {
            for remaining in 0..=23 {
                for (j, &add) in sums.iter().take(remaining + 1).enumerate() {
                    upper[i][remaining] =
                        upper[i][remaining].max(add + upper[i + 1][remaining - j]);
                }
            }
        }
        Self {
            pair,
            plan,
            groups,
            upper,
            spells: [0; 23],
        }
    }

    fn walk(&mut self, i: usize, used: usize, raw: f64, best: &mut Option<ResultDeck>) {
        let left = 23 - used;
        // Ignore plan prerequisites and the mana gate for an admissible upper bound.
        let bound = raw + self.upper[i][left];
        let floor = best.as_ref().map_or(-1., |r| r.value);
        if !bound.is_finite() || calibrate(self.pair, bound.clamp(0., 1.)) <= floor + EPS {
            return;
        }
        if left == 0 {
            let (value, plan) = score(METHOD, &self.spells, self.pair);
            if plan != self.plan || value <= floor + EPS {
                return;
            }
            let pair = PAIRS[self.pair];
            let deck = Deck {
                pair,
                spells: self.spells,
                stats: deck::evaluate_deck(&self.spells, pair),
            };
            let mana = tempo::mana_gate(&deck, 2000);
            if mana >= 6.5 {
                *best = Some(ResultDeck {
                    deck,
                    value,
                    plan,
                    pair: self.pair,
                    mana,
                });
            }
            return;
        }
        let (id, sums) = &self.groups[i];
        let count = left.min(sums.len() - 1);
        let first = (0..=count)
            .max_by(|&a, &b| {
                (sums[a] + self.upper[i + 1][left - a])
                    .total_cmp(&(sums[b] + self.upper[i + 1][left - b]))
            })
            .unwrap();
        let id = *id;
        for j in std::iter::once(first).chain((0..=count).filter(|&k| k != first)) {
            self.spells[used..used + j].fill(id);
            self.walk(i + 1, used + j, raw + self.groups[i].1[j], best);
        }
    }
}

fn exact(pool: &[CardId; 42], mut best: Option<ResultDeck>) -> Option<ResultDeck> {
    for (pair, &colors) in PAIRS.iter().enumerate() {
        let mut ids: Vec<_> = pool
            .iter()
            .copied()
            .filter(|&id| deck::eligible(id, colors))
            .collect();
        if ids.len() < 23 {
            continue;
        }
        ids.sort_unstable();
        for plan in 0..=P {
            if plan < P {
                let k = &MODEL.plans[plan];
                let count = |mask: fn(&Card) -> u16| {
                    ids.iter()
                        .filter(|&&id| mask(&MODEL.cards[id as usize]) & (1 << plan) != 0)
                        .count()
                };
                if (k.name != "federation" && count(|c| c.source) < k.source as usize)
                    || count(|c| c.payoff) < k.payoff as usize
                {
                    continue;
                }
            }
            let base = RESIDUAL.groups[pair * (P + 1) + plan][0];
            Search::new(pair, plan, &ids).walk(0, 0, base, &mut best);
        }
    }
    best
}

// Replay every seat from the same openings. Reject a swap if any subsequent
// pick of the original line disappears, including on the wheel.
fn replay(seed: u64, pool: &[CardId; 42]) -> bool {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    for &id in pool {
        let Some(i) = draft.pack(0).unwrap().iter().position(|&x| x == id) else {
            return false;
        };
        bots.advance(&mut draft, Some(i));
    }
    true
}

fn swaps(
    seed: u64,
    pool: &mut [CardId; 42],
    mut best: Option<ResultDeck>,
    report: bool,
) -> (Option<ResultDeck>, bool) {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    let mut count = 0;
    let mut legal = 0;
    let mut step = None;
    let mut replacement = 0;
    for (t, &id) in pool.iter().enumerate() {
        let pack = draft.pack(0).unwrap();
        let pos = pack.iter().position(|&x| x == id).unwrap();
        for (i, &other) in pack.iter().enumerate() {
            if other == id || pack[..i].contains(&other) {
                continue;
            }
            count += 1;
            let mut alt = *pool;
            alt[t] = other;
            if !replay(seed, &alt) {
                continue;
            }
            legal += 1;
            // best is the incumbent over all legal lines evaluated so far.
            let previous = best.as_ref().map_or(-1., |d| d.value);
            best = exact(&alt, best);
            if best.as_ref().is_some_and(|d| d.value > previous + EPS) {
                step = Some(t);
                replacement = other;
            }
        }
        bots.advance(&mut draft, Some(pos));
    }
    if report {
        print!(
            " {} {} {}",
            count,
            legal,
            best.as_ref().map_or(-1., |d| d.value)
        );
        if let Some(t) = step {
            print!(" {} {} {}", t, pool[t], replacement);
        } else {
            print!(" -1 -1 -1");
        }
    }
    if let Some(t) = step {
        pool[t] = replacement;
    }
    (best, step.is_some())
}

// These lines make no use of the active table's future. Only the choice
// of which completed line to compare against uses hindsight.
fn fixed_color(seed: u64, p: usize) -> [CardId; 42] {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    std::array::from_fn(|_| {
        let pack = draft.pack(0).unwrap();
        let idx = (0..pack.len())
            .filter(|&i| deck::eligible(pack[i], PAIRS[p]))
            .min_by_key(|&i| rank(METHOD, pack[i], p, P));
        bots.advance(&mut draft, idx)[0]
    })
}

pub fn run(start: u64, pods: u32, samples: usize, picks: bool) {
    for n in 0..pods {
        let seed = start.wrapping_add(n as u64);
        let futures = continuations(METHOD, seed, samples);
        let mut pool = draft(METHOD, seed, &futures, false);
        let live = build(METHOD, &pool);
        let orig = live.as_ref().map(|r| r.value);
        let best = exact(&pool, live);
        print!(
            "{} {} {} {}",
            seed,
            orig.unwrap_or(-1.),
            best.as_ref().map_or(-1., |r| r.value),
            best.as_ref().map_or("-", |r| MODEL.pairs[r.pair])
        );
        if picks {
            let mut current = best;
            let mut changes = 0;
            for round in 0..3 {
                let improved;
                (current, improved) = swaps(seed, &mut pool, current, round == 0);
                if !improved {
                    break;
                }
                changes += 1;
            }
            print!(" {} {}", changes, current.as_ref().map_or(-1., |d| d.value));
            let mut forced = None;
            let mut black_red = -1.;
            for (p, &name) in MODEL.pairs.iter().enumerate() {
                let alt = fixed_color(seed, p);
                let result = build(METHOD, &alt);
                if name == "BR" {
                    black_red = result.as_ref().map_or(-1., |r| r.value);
                }
                if let Some(built) = result
                    && forced
                        .as_ref()
                        .is_none_or(|r: &ResultDeck| r.value < built.value)
                {
                    forced = Some(built);
                }
            }
            print!(
                " {} {} {black_red}",
                forced.as_ref().map_or(-1., |r| r.value),
                forced.as_ref().map_or("-", |r| MODEL.pairs[r.pair])
            );
        }
        println!();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn exact_matches_enumeration_with_duplicates_and_plan_changes() {
        let mut pool = [147; 42]; // Basic lands cannot occupy spell slots.
        pool[..24].copy_from_slice(&[
            18, 19, 20, 20, 43, 54, 102, 130, 130, 156, 162, 208, 240, 240, 252, 252, 264, 276,
            290, 298, 302, 310, 334, 162,
        ]);
        let mut expected = 0.0_f64;
        for (pair, &colors) in PAIRS.iter().enumerate() {
            for skip in 0..24 {
                let mut spells = pool[..24].to_vec();
                spells.remove(skip);
                if !spells.iter().all(|&id| deck::eligible(id, colors)) {
                    continue;
                }
                let spells = spells.try_into().unwrap();
                let deck = Deck {
                    pair: colors,
                    spells,
                    stats: deck::evaluate_deck(&spells, colors),
                };
                if tempo::mana_gate(&deck, 2000) >= 6.5 {
                    expected = expected.max(score(METHOD, &spells, pair).0);
                }
            }
        }
        assert!(expected > 0.);
        let best = exact(&pool, None).unwrap();
        assert!((best.value - expected).abs() < EPS);
        pool.reverse();
        assert!((exact(&pool, build(METHOD, &pool)).unwrap().value - expected).abs() < EPS);
        assert!(exact(&[147; 42], None).is_none());
    }

    #[test]
    fn replay_requires_all_picks_to_survive() {
        let seed = 42;
        let mut pool = fixed_color(seed, 7);
        assert!(replay(seed, &pool));
        pool[41] = CardId::MAX;
        assert!(!replay(seed, &pool));
    }
}
