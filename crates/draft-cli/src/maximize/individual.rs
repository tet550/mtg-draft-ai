//! Expected top-23 additive log-odds. One signed coefficient per card.
use super::{empirical::Distribution, *};

const SLOTS: usize = 23;
const SCALE: f64 = 1_000_000.;

struct Pair {
    rank: Vec<usize>,
    levels: Vec<i64>,
    start: usize,
}

struct Ratings {
    histories: i64,
    intercept: i64,
    empty: i64,
    weights: Vec<i64>,
    pairs: Vec<Pair>,
    stride: usize,
    indices: Vec<usize>,
    rows: Vec<Distribution>,
}

static RATINGS: LazyLock<Ratings> = LazyLock::new(|| {
    let bytes = include_bytes!("../../../../data/trk/individual.bin");
    assert_eq!(&bytes[..4], b"LOG1");
    let n = u16::from_le_bytes([bytes[4], bytes[5]]);
    let size = u16::from_le_bytes([bytes[6], bytes[7]]) as usize;
    let (values, rest) = bytes[8..].split_at(4 * (INFO.len() + 1));
    let mut coeff = values
        .as_chunks::<4>()
        .0
        .iter()
        .map(|&x| i64::from(i32::from_le_bytes(x)));
    let intercept = coeff.next().unwrap();
    let weights: Vec<_> = coeff.collect();
    // Unfilled slots must rank strictly below even the weakest legal spell.
    let empty = weights.iter().min().unwrap() - 1;
    let mut stride = 0;
    let mut pairs = Vec::new();
    for colors in PAIRS {
        let legal = |id: usize| deck::eligible(id as CardId, colors);
        let mut levels: Vec<_> = (0..weights.len())
            .filter(|&id| legal(id))
            .map(|id| weights[id])
            .collect();
        levels.sort_unstable();
        levels.dedup();
        let rank = weights
            .iter()
            .enumerate()
            .map(|(id, w)| {
                if legal(id) {
                    levels.binary_search(w).unwrap() + 1
                } else {
                    0
                }
            })
            .collect();
        let start = stride;
        stride += levels.len();
        pairs.push(Pair {
            rank,
            levels,
            start,
        });
    }
    assert!(n > 0 && rest.len() == 2 * (42 * stride + size * (SLOTS + 1)));
    let mut words = rest
        .as_chunks::<2>()
        .0
        .iter()
        .copied()
        .map(u16::from_le_bytes);
    let indices: Vec<_> = words.by_ref().take(42 * stride).map(usize::from).collect();
    assert!(indices.iter().all(|&i| i < size));
    let rows = (0..size)
        .map(|_| {
            Distribution::new(
                std::array::from_fn(|_| u32::from(words.next().unwrap())),
                n.into(),
            )
        })
        .collect();
    Ratings {
        histories: n.into(),
        intercept,
        empty,
        weights,
        pairs,
        stride,
        indices,
        rows,
    }
});

pub(super) struct Projection {
    pub(super) values: [f64; 14],
    pub(super) pairs: [usize; 14],
}

pub(super) fn project(pack: &[CardId], pool: &[CardId]) -> Projection {
    let r = &*RATINGS;
    let mut result = Projection {
        values: [0.; 14],
        pairs: [0; 14],
    };
    let mut best = [(false, i64::MIN); 14];
    let remaining = 41 - pool.len();
    for (p, pair) in r.pairs.iter().enumerate() {
        let rank = |id: CardId| pair.rank[id as usize];
        let mut count = vec![0usize; pair.levels.len() + 1];
        for &id in pool {
            count[rank(id)] += 1;
        }
        let owned = pool.len() - count[0];
        let mut hits = owned;
        let mut gains = vec![0i64; count.len()];
        let mut prev = r.empty;
        let mut base = (r.intercept + SLOTS as i64 * prev) * r.histories;
        // Integrate capped counts over non-uniform gaps between signed weights.
        for (q, &level) in pair.levels.iter().enumerate() {
            let row = &r.rows[r.indices[pool.len() * r.stride + pair.start + q]];
            let gap = level - prev;
            base += gap * i64::from(row.total[hits.min(SLOTS)]);
            gains[q + 1] = gains[q] + gap * i64::from(row.less[SLOTS.saturating_sub(hits)]);
            hits -= count[q + 1];
            prev = level;
        }
        for (j, &id) in pack.iter().enumerate() {
            let k = rank(id);
            let possible = owned + usize::from(k > 0) + remaining >= SLOTS;
            let key = (possible, base + gains[k]);
            if key > best[j] {
                best[j] = key;
                result.pairs[j] = p;
            }
        }
    }
    let feasible = best.iter().any(|x| x.0);
    for (j, &(ok, total)) in best.iter().take(pack.len()).enumerate() {
        // Never voluntarily lose the last feasible two-color pool.
        result.values[j] = if feasible && !ok {
            (r.intercept + SLOTS as i64 * r.empty - 1) as f64 / SCALE
        } else {
            total as f64 / (SCALE * r.histories as f64)
        };
    }
    result
}

pub(super) fn build(pool: &[CardId; 42]) -> Option<ResultDeck> {
    let r = &*RATINGS;
    let weight = |id: CardId| r.weights[id as usize];
    let mut best = None;
    for (p, pair) in PAIRS.into_iter().enumerate() {
        let mut list: Vec<_> = pool
            .iter()
            .copied()
            .filter(|&id| deck::eligible(id, pair))
            .collect();
        if list.len() < SLOTS {
            continue;
        }
        list.sort_unstable_by_key(|&id| (-weight(id), id));
        let spells: [CardId; SLOTS] = list[..SLOTS].try_into().unwrap();
        let logit = r.intercept + spells.iter().copied().map(weight).sum::<i64>();
        if best.is_none_or(|(score, _, _)| logit > score) {
            best = Some((logit, p, spells));
        }
    }
    let (logit, p, spells) = best?;
    let pair = PAIRS[p];
    let deck = Deck {
        pair,
        spells,
        stats: deck::evaluate_deck(&spells, pair),
    };
    Some(ResultDeck {
        value: 1. / (1. + (-(logit as f64) / SCALE).exp()),
        plan: P,
        pair: p,
        mana: tempo::mana_gate(&deck, 2000),
        deck,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn complete_pool_matches_last_projection_and_direct_best_23() {
        let pool = draft(Search::Individual, 42, &[], false);
        let result = build(&pool).unwrap();
        let mut best = i64::MIN;
        for colors in PAIRS {
            let mut weights: Vec<_> = pool
                .iter()
                .filter(|&&id| deck::eligible(id, colors))
                .map(|&id| RATINGS.weights[id as usize])
                .collect();
            if weights.len() >= SLOTS {
                weights.sort_unstable();
                best = best.max(weights.iter().rev().take(SLOTS).sum::<i64>());
            }
        }
        let logit = (RATINGS.intercept + best) as f64 / SCALE;
        assert_eq!(project(&pool[41..], &pool[..41]).values[0], logit);
        assert_eq!(result.value, 1. / (1. + (-logit).exp()));
    }

    #[test]
    fn negative_cards_count_but_lands_do_not() {
        let r = &*RATINGS;
        let id = (0..INFO.len()).min_by_key(|&i| r.weights[i]).unwrap() as CardId;
        let land = INFO.iter().position(|c| c.land).unwrap() as CardId;
        assert!(r.weights[id as usize] < 0);
        let mut pool = [land; 42];
        pool[..22].fill(id);
        assert!(build(&pool).is_none());
        let pick = project(&[land, id], &pool[..40]);
        assert!(pick.values[1] > pick.values[0]);
        pool[41] = id;
        let last = project(&[id], &pool[..41]).values[0];
        let result = build(&pool).unwrap();
        assert_eq!(result.deck.spells, [id; 23]);
        assert!((result.value - 1. / (1. + (-last).exp())).abs() < 1e-12);
    }
}
