//! Expected sum of the best 23 fixed grades. Integer arithmetic until display.
use super::*;

const LEVELS: usize = 10;
const SLOTS: usize = 23;
const PLANS: usize = P + 1;
const STEPS: usize = 42;
type Counts = [usize; LEVELS];

pub(super) struct Distribution {
    // less[k] = number of histories with fewer than k future hits.
    pub(super) less: [u32; SLOTS + 1],
    // total[k] = sum of min(23, k + future hits) across histories.
    pub(super) total: [u32; SLOTS + 1],
}

impl Distribution {
    pub(super) fn new(hist: [u32; SLOTS + 1], n: u32) -> Self {
        assert_eq!(hist.iter().sum::<u32>(), n);
        let mut less = [0; SLOTS + 1];
        let mut total = [0; SLOTS + 1];
        total[SLOTS] = n * SLOTS as u32;
        for k in 1..=SLOTS {
            less[k] = less[k - 1] + hist[k - 1];
            total[SLOTS - k] = total[SLOTS - k + 1] - less[k];
        }
        Self { less, total }
    }
}

struct Table {
    n: u32,
    mapping: &'static [u8],
    indices: Vec<usize>,
    rows: Vec<Distribution>,
}

static TABLE: LazyLock<Table> = LazyLock::new(|| {
    let data = include_bytes!("../../../../data/trk/empirical.bin");
    assert_eq!(&data[..4], b"TRK1");
    let n = u32::from(u16::from_le_bytes([data[4], data[5]]));
    let vectors = data[6] as usize;
    let size = u16::from_le_bytes([data[7], data[8]]) as usize;
    let (mapping, rest) = data[9..].split_at(PAIRS.len() * PLANS);
    let count = vectors * STEPS * LEVELS;
    assert!(n > 0 && mapping.iter().all(|&v| (v as usize) < vectors));
    assert_eq!(rest.len(), 2 * (count + size * (SLOTS + 1)));
    let mut words = rest
        .as_chunks::<2>()
        .0
        .iter()
        .copied()
        .map(u16::from_le_bytes);
    let indices: Vec<_> = words.by_ref().take(count).map(usize::from).collect();
    assert!(indices.iter().all(|&i| i < size));
    let rows = (0..size)
        .map(|_| Distribution::new(std::array::from_fn(|_| u32::from(words.next().unwrap())), n))
        .collect();
    Table {
        n,
        mapping,
        indices,
        rows,
    }
});

fn rows(pair: usize, plan: usize, step: usize) -> [&'static Distribution; LEVELS] {
    let vector = TABLE.mapping[pair * PLANS + plan] as usize;
    let pos = (vector * STEPS + step) * LEVELS;
    std::array::from_fn(|i| &TABLE.rows[TABLE.indices[pos + i]])
}

fn grade(id: CardId, pair: usize, plan: usize) -> usize {
    if deck::eligible(id, PAIRS[pair]) {
        MODEL.cards[id as usize].grade[plan][pair] as usize
    } else {
        0
    }
}

fn known(pool: &[CardId], pair: usize, plan: usize) -> Counts {
    let mut counts = [0; LEVELS];
    for &id in pool {
        for n in &mut counts[..grade(id, pair, plan)] {
            *n += 1;
        }
    }
    counts
}

#[derive(Default, Clone, Copy)]
struct Estimate {
    pair: usize,
    plan: usize,
    total: u32,
}

pub(super) struct Projection {
    estimates: [Estimate; 14],
    baseline: u32,
}

impl Projection {
    pub(super) fn values(&self) -> [f64; 14] {
        self.estimates.map(|e| points(e.total))
    }

    pub(super) fn report(&self, i: usize, pack: &[CardId], pool: &[CardId]) {
        let Estimate { pair, plan, total } = self.estimates[i];
        let name = MODEL.plans.get(plan).map_or("all", |k| k.name);
        let dist = rows(pair, plan, pool.len());
        let mut k = known(pool, pair, plan);
        let v = grade(pack[i], pair, plan);
        // Strict improvement excludes ties with the 23rd card.
        let strict = if v == 0 {
            0
        } else {
            dist[v - 1].less[SLOTS.saturating_sub(k[v - 1])]
        };
        for x in &mut k[..v] {
            *x += 1;
        }
        let at_least =
            |q: usize, need: usize| TABLE.n - dist[q - 1].less[need.saturating_sub(k[q - 1])];
        let cutoff = (1..=LEVELS).map(|q| at_least(q, SLOTS)).sum();
        let prob = |n: u32| f64::from(n) / f64::from(TABLE.n);
        println!(
            concat!(
                r#"{{"card_id":{},"index":{},"projections":{:?},"pair":"{}","plan":"{}","#,
                r#""gain":{},"expected_23rd":{},"p_strict_upgrade":{},"p_4_ge_5":{},"p_2_5_ge_23":{}}}"#
            ),
            pack[i],
            i,
            &self.values()[..pack.len()],
            MODEL.pairs[pair],
            name,
            points(total - self.baseline),
            points(cutoff),
            prob(strict),
            prob(at_least(8, 5)),
            prob(at_least(5, 23))
        );
    }
}

fn points(total: u32) -> f64 {
    f64::from(total) / (2. * f64::from(TABLE.n))
}

pub(super) fn project(pack: &[CardId], pool: &[CardId]) -> Projection {
    let mut result = Projection {
        estimates: [Estimate::default(); 14],
        baseline: 0,
    };
    for pair in 0..PAIRS.len() {
        // Prefer generic grades on exact ties.
        for plan in (0..PLANS).rev() {
            let k = known(pool, pair, plan);
            let dist = rows(pair, plan, pool.len());
            let mut base = 0;
            let mut gains = [0; LEVELS + 1];
            for q in 0..LEVELS {
                base += dist[q].total[k[q].min(SLOTS)];
                gains[q + 1] = gains[q] + dist[q].less[SLOTS.saturating_sub(k[q])];
            }
            result.baseline = result.baseline.max(base);
            for (&id, e) in pack.iter().zip(&mut result.estimates) {
                let total = base + gains[grade(id, pair, plan)];
                if total > e.total {
                    *e = Estimate { pair, plan, total };
                }
            }
        }
    }
    result
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capped_total_and_increment_match_direct_counting() {
        let hits = [0, 1, 4, 4, 22, 23, 32];
        let mut hist = [0; SLOTS + 1];
        for n in hits {
            hist[n.min(SLOTS)] += 1;
        }
        let d = Distribution::new(hist, hits.len() as u32);
        for k in 0..=SLOTS {
            let direct = |owned: usize| {
                hits.iter()
                    .map(|&n| (n + owned).min(SLOTS) as u32)
                    .sum::<u32>()
            };
            assert_eq!(d.total[k], direct(k));
            assert_eq!(d.less[SLOTS - k], direct(k + 1) - direct(k));
        }
    }

    #[test]
    fn last_pick_equals_best_fixed_plan_top_23() {
        let pool: Vec<_> = Sampler(42)
            .pod()
            .into_iter()
            .flatten()
            .flatten()
            .take(41)
            .collect();
        let pack = [183];
        let mut best = 0;
        for pair in 0..PAIRS.len() {
            for plan in 0..PLANS {
                let mut grades: Vec<_> = pool
                    .iter()
                    .chain(&pack)
                    .map(|&id| grade(id, pair, plan))
                    .collect();
                grades.sort_unstable();
                best = best.max(grades.iter().rev().take(SLOTS).sum::<usize>());
            }
        }
        assert_eq!(project(&pack, &pool).values()[0], best as f64 / 2.);
    }
}
