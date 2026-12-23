//! Deterministic two-colour projections. Each budget is an empirical quantile
//! of acquisition cost, not a quantile of win rate.
use super::*;

const LEVELS: usize = 5;
const WEIGHTS: [f64; LEVELS] = [0.15, 0.225, 0.25, 0.225, 0.15];
type Slots = Vec<CardId>;

struct Supply {
    caps: [u32; LEVELS],
    // Index k is the total cost of k additional copies, in millinats.
    costs: Vec<Vec<u32>>,
    ids: Slots,
}
static TABLE: LazyLock<Vec<Supply>> = LazyLock::new(|| {
    let mut rows = include_str!("../../../../data/trk/supply.txt").lines();
    assert!(rows.next().unwrap().parse::<usize>().unwrap() > 0);
    let result: Vec<_> = rows
        .enumerate()
        .map(|(index, row)| {
            let mut fields = row.split_whitespace();
            let caps = std::array::from_fn(|_| fields.next().unwrap().parse().unwrap());
            assert!(caps.is_sorted());
            let mut costs = vec![vec![0]; INFO.len()];
            let mut ids = vec![];
            for token in fields {
                let (id, cost) = token.split_once(':').unwrap();
                let id: CardId = id.parse().unwrap();
                assert!(deck::eligible(id, PAIRS[index / 42]));
                let prices = &mut costs[id as usize];
                if prices.len() == 1 {
                    ids.push(id);
                }
                prices.push(cost.parse().unwrap());
                assert!(prices.is_sorted() && prices.len() <= 42 - index % 42);
            }
            Supply { caps, costs, ids }
        })
        .collect();
    assert_eq!(result.len(), 420);
    result
});

struct Problem<'a> {
    supply: &'a Supply,
    pair: usize,
    remaining: usize,
    free: Vec<usize>,
    ids: Slots,
}

#[derive(Clone)]
struct DeckState {
    list: Slots,
    used: Vec<usize>,
    cost: u32,
    future: usize,
}

impl Problem<'_> {
    fn new(pair: usize, pool: &[CardId]) -> Self {
        let supply = &TABLE[pair * 42 + pool.len()];
        let mut problem = Self {
            supply,
            pair,
            remaining: 41 - pool.len(),
            free: vec![0; INFO.len()],
            ids: supply.ids.clone(),
        };
        for &id in pool {
            if deck::eligible(id, PAIRS[pair]) {
                problem.include(id);
            }
        }
        problem
    }
    fn include(&mut self, id: CardId) {
        let i = id as usize;
        if self.free[i] == 0 && self.supply.costs[i].len() == 1 {
            self.ids.push(id);
        }
        self.free[i] += 1;
    }

    fn next(&self, d: &DeckState, id: CardId) -> Option<(u32, usize)> {
        let i = id as usize;
        if d.used[i] < self.free[i] {
            return Some((0, 0));
        }
        let n = d.used[i] - self.free[i];
        let costs = &self.supply.costs[i];
        Some((*costs.get(n + 1)? - costs[n], 1))
    }

    // Reprice the starting deck whenever the pool, turn or candidate changes.
    fn start(&self, seed: &[CardId], cap: u32) -> DeckState {
        let mut d = DeckState {
            list: vec![],
            used: vec![0; INFO.len()],
            cost: 0,
            future: 0,
        };
        for &id in seed {
            if let Some((cost, n)) = self.next(&d, id)
                && d.cost + cost <= cap
                && d.future + n <= self.remaining
            {
                d.add(id, cost, n);
            }
        }
        while d.list.len() < 23 {
            let choice = self
                .ids
                .iter()
                .filter_map(|&id| {
                    let (cost, n) = self.next(&d, id)?;
                    (d.future + n <= self.remaining && d.cost + cost <= cap)
                        .then(|| (cost, n, rank(id, self.pair, P), id))
                })
                .min();
            let Some((cost, n, _, id)) = choice else {
                break;
            };
            d.add(id, cost, n);
        }
        d
    }

    fn optimize(&self, seed: &[CardId], cap: u32, mut only: Option<CardId>) -> (Slots, f64) {
        let mut d = self.start(seed, cap);
        if d.list.len() < 23 && !seed.is_empty() {
            let cheap = self.start(&[], cap);
            if cheap.list.len() > d.list.len() {
                d = cheap;
            }
        }
        loop {
            let full =
                (d.list.len() == 23).then(|| Projected::new(&CURVE_MODEL, &d.list, self.pair));
            let mut best = full
                .as_ref()
                .map_or_else(|| score(&CURVE_MODEL, &d.list, self.pair).0, |s| s.base);
            let mut change = None;
            // A full base is already locally optimal. Unless the candidate
            // freed some budget, only swaps adding it can improve the first step.
            let options = only
                .as_ref()
                .map_or(self.ids.as_slice(), std::slice::from_ref);
            for &id in options {
                let Some((cost, n)) = self.next(&d, id) else {
                    continue;
                };
                for j in 0..d.list.len() {
                    let old = d.list[j];
                    if old == id || (j > 0 && d.list[j - 1] == old) {
                        continue;
                    }
                    let i = old as usize;
                    let k = d.used[i].saturating_sub(self.free[i]);
                    let prices = &self.supply.costs[i];
                    let refund = prices[k] - prices[k.saturating_sub(1)];
                    let total = d.cost + cost - refund;
                    let future = d.future + n - usize::from(k > 0);
                    if total > cap || future > self.remaining {
                        continue;
                    }
                    let value = if let Some(state) = &full {
                        state.replace(old, id)
                    } else {
                        d.list[j] = id;
                        let v = score(&CURVE_MODEL, &d.list, self.pair).0;
                        d.list[j] = old;
                        v
                    };
                    if value > best {
                        best = value;
                        change = Some((j, id, total, future));
                    }
                }
            }
            let Some((j, id, total, future)) = change else {
                return (d.list, best);
            };
            only = None;
            d.used[d.list[j] as usize] -= 1;
            d.used[id as usize] += 1;
            d.list[j] = id;
            d.cost = total;
            d.future = future;
            if d.list.len() < 23 {
                d = self.start(&d.list, cap);
            }
        }
    }
}
impl DeckState {
    fn add(&mut self, id: CardId, cost: u32, n: usize) {
        self.list.push(id);
        self.used[id as usize] += 1;
        self.cost += cost;
        self.future += n;
    }
}

#[derive(Default)]
pub(super) struct Prior {
    pool: Option<Slots>,
    seeds: [[Slots; LEVELS]; 10],
}

#[derive(Clone, Copy, Default)]
pub(super) struct Estimate {
    pub pair: usize,
    pub scores: [f64; LEVELS],
    pub sizes: [usize; LEVELS],
    pub mean: f64,
}

impl Prior {
    pub(super) fn evaluate(&mut self, pack: &[CardId], pool: &[CardId]) -> [Estimate; 14] {
        let mut results = [Estimate::default(); 14];
        // Replay missing low-budget starts for standalone queries. This keeps
        // recommendations identical for a line alone and a stream of picks.
        let first = self
            .pool
            .as_ref()
            .filter(|last| pool.len() > last.len() && pool.starts_with(last))
            .map_or(0, |last| last.len() + 1);
        for (p, &pair) in PAIRS.iter().enumerate() {
            let mut warm = if first > 0 {
                self.seeds[p][0].clone()
            } else {
                vec![]
            };
            for t in first..pool.len() {
                let problem = Problem::new(p, &pool[..t]);
                warm = problem.optimize(&warm, problem.supply.caps[0], None).0;
            }
            let mut problem = Problem::new(p, pool);
            let supply = problem.supply;
            let mut base = Estimate {
                pair: p,
                ..Default::default()
            };
            let mut previous = warm;
            for (level, &cap) in supply.caps.iter().enumerate() {
                let (list, value) = problem.optimize(&previous, cap, None);
                base.scores[level] = value;
                base.sizes[level] = list.len();
                self.seeds[p][level] = list.clone();
                previous = list;
            }
            for (index, &id) in pack.iter().enumerate() {
                let mut estimate = base;
                if deck::eligible(id, pair) {
                    let len = problem.ids.len();
                    problem.include(id);
                    for (level, &cap) in supply.caps.iter().enumerate() {
                        let seed = &self.seeds[p][level];
                        let only = (seed.len() == 23
                            && seed.iter().filter(|&&x| x == id).count()
                                < problem.free[id as usize])
                            .then_some(id);
                        let (list, value) = problem.optimize(seed, cap, only);
                        if value > estimate.scores[level] {
                            estimate.scores[level] = value;
                            estimate.sizes[level] = list.len();
                        }
                        // A cheaper solution remains feasible under a larger cap.
                        if level > 0 && estimate.scores[level] < estimate.scores[level - 1] {
                            estimate.scores[level] = estimate.scores[level - 1];
                            estimate.sizes[level] = estimate.sizes[level - 1];
                        }
                    }
                    problem.free[id as usize] -= 1;
                    problem.ids.truncate(len);
                }
                // Commit to a single pair across all levels, avoiding hindsight.
                estimate.mean = estimate
                    .scores
                    .iter()
                    .zip(WEIGHTS)
                    .map(|(v, w)| v * w)
                    .sum();
                if estimate.mean > results[index].mean {
                    results[index] = estimate;
                }
            }
        }
        self.pool = Some(pool.to_vec());
        results
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn budgets_and_inventory() {
        for pair in 0..10 {
            for turn in [0, 20, 40, 41] {
                let problem = Problem::new(pair, &vec![0; turn]);
                let cap = problem.supply.caps[2];
                let (list, _) = problem.optimize(&[], cap, None);
                let mut used = vec![0usize; INFO.len()];
                for &id in &list {
                    used[id as usize] += 1;
                }
                let mut cost = 0;
                let mut future = 0;
                for (i, n) in used.iter().enumerate() {
                    let k = n.saturating_sub(problem.free[i]);
                    future += k;
                    cost += problem.supply.costs[i][k];
                }
                assert!(cost <= cap && future <= 41 - turn && list.len() <= 23);
                if turn == 41 {
                    assert!(problem.supply.ids.is_empty());
                }
            }
        }
    }
    #[test]
    fn same_observation_alone_or_in_sequence() {
        let mut prior = Prior::default();
        prior.evaluate(&[1], &[]);
        let estimate = prior.evaluate(&[0, 1], &[1])[0];
        let reverse = Prior::default().evaluate(&[1, 0], &[1])[1];
        assert_eq!(estimate.scores, reverse.scores);
        assert!(estimate.scores.is_sorted());
        assert!(estimate.mean > 0. && estimate.mean < 1.);
    }
}
