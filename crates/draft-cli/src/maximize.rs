//! Seat zero maximizes estimated deck value over independent continuations.
use crate::{
    bot::{Bots, CARDS, Policy},
    deck::{self, Deck, INFO},
    tempo,
    trk::Sampler,
};
use draft_core::{CardId, Draft};
use std::sync::LazyLock;
pub(crate) mod curve;
use curve::Curve;
mod empirical;
mod individual;
mod prior;
mod projection;
use projection::Projected;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Search {
    Legacy,
    Ranked,
    Swap,
    Local,
    Curve,
    Prior,
    Empirical,
    Individual,
}
impl Search {
    pub fn parse(s: &str) -> Option<Self> {
        match s {
            "legacy" => Some(Self::Legacy),
            "ranked" => Some(Self::Ranked),
            "swap" => Some(Self::Swap),
            "individual" => Some(Self::Individual),
            "empirical" => Some(Self::Empirical),
            "prior" => Some(Self::Prior),
            "curve" => Some(Self::Curve),
            "local" => Some(Self::Local),
            _ => None,
        }
    }
    fn uses_samples(self) -> bool {
        !matches!(self, Self::Empirical | Self::Prior | Self::Individual)
    }
    fn model(self) -> &'static Model {
        if matches!(self, Self::Curve | Self::Prior | Self::Empirical) {
            &CURVE_MODEL
        } else {
            &MODEL
        }
    }
}

const P: usize = 13;
const PAIRS: [[usize; 2]; 10] = [
    [0, 1],
    [0, 2],
    [0, 3],
    [0, 4],
    [1, 2],
    [1, 3],
    [1, 4],
    [2, 3],
    [2, 4],
    [3, 4],
];
struct Plan {
    name: &'static str,
    pair: usize,
    source: u8,
    payoff: u8,
}
#[derive(Default)]
struct Card {
    source: u16,
    payoff: u16,
    types: u128,
    grade: [[u8; 10]; P + 1],
}
struct Model {
    pairs: Vec<&'static str>,
    weights: Vec<f64>,
    plans: Vec<Plan>,
    cards: Vec<Card>,
}
static MODEL: LazyLock<Model> = LazyLock::new(|| load(false));
static CURVE_MODEL: LazyLock<Model> = LazyLock::new(|| load(true));
fn load(curve: bool) -> Model {
    let mut rows = include_str!("../../../data/trk/pick_model.txt").lines();
    let pairs = rows.next().unwrap().split_whitespace().collect();
    let default = rows.next().unwrap();
    let weights: Vec<f64> = (if curve {
        include_str!("../../../data/trk/curve_weights.txt")
    } else {
        default
    })
    .split_whitespace()
    .map(|s| s.parse().unwrap())
    .collect();
    let plans: Vec<_> = rows
        .map(|row| {
            let mut fields = row.split_whitespace();
            Plan {
                name: fields.next().unwrap(),
                pair: fields.next().unwrap().parse().unwrap(),
                source: fields.next().unwrap().parse().unwrap(),
                payoff: fields.next().unwrap().parse().unwrap(),
            }
        })
        .collect();
    assert_eq!(plans.len(), P);
    assert_eq!(weights.len(), 11 + P + 2 * usize::from(curve));
    fn grades(s: &str) -> [u8; 10] {
        s.chars()
            .map(|c| c.to_digit(16).unwrap() as u8)
            .collect::<Vec<_>>()
            .try_into()
            .unwrap()
    }
    let cards: Vec<_> = include_str!("../../../data/trk/pick_cards.txt")
        .lines()
        .map(|row| {
            if row == "-" {
                return Card::default();
            }
            let mut f = row.split_whitespace();
            let source = f.next().unwrap().parse().unwrap();
            let payoff = f.next().unwrap().parse().unwrap();
            let types = f.next().unwrap().parse().unwrap();
            let mut grade = [grades(f.next().unwrap()); P + 1];
            for field in f {
                let (k, v) = field.split_once('=').unwrap();
                grade[k.parse::<usize>().unwrap()] = grades(v);
            }
            Card {
                source,
                payoff,
                types,
                grade,
            }
        })
        .collect();
    assert_eq!(cards.len(), INFO.len());
    Model {
        pairs,
        weights,
        plans,
        cards,
    }
}

fn rank(id: CardId, pair: usize, plan: usize) -> (i32, i32, CardId) {
    let value = i32::from(MODEL.cards[id as usize].grade[plan][pair]);
    (-value, CARDS[id as usize].alsa, id)
}

fn score(model: &Model, list: &[CardId], pair: usize) -> (f64, usize) {
    let mut curve = Curve::default();
    // Treat unfilled slots as three-drops for tempo only. Their grade stays zero.
    curve.0[2] = (23 - list.len()) as u8;
    let mut source = [0u8; P];
    let mut payoff = [0u8; P];
    let mut types = 0;
    for &id in list {
        let c = &model.cards[id as usize];
        curve.add(id);
        types |= c.types;
        for (mut bits, counts) in [(c.source, &mut source), (c.payoff, &mut payoff)] {
            while bits != 0 {
                counts[bits.trailing_zeros() as usize] += 1;
                bits &= bits - 1;
            }
        }
    }
    let (logit, plan) = strategy(model, pair, source, payoff, types);
    // Missing spells occupy zero-value slots; never emit an incomplete deck.
    let sum: u32 = list
        .iter()
        .map(|&id| model.cards[id as usize].grade[plan][pair] as u32)
        .sum();
    (probability(model, logit, sum, curve), plan)
}
fn strategy(
    model: &Model,
    pair: usize,
    mut source: [u8; P],
    payoff: [u8; P],
    types: u128,
) -> (f64, usize) {
    let mut logit = model.weights[pair];
    let mut plan = P;
    let mut best = None;
    for (i, k) in model.plans.iter().enumerate() {
        // Two basic land names at most, so worlds cannot meet its threshold.
        if k.name == "federation" {
            source[i] = types.count_ones() as u8
        }
        if source[i] >= k.source && payoff[i] >= k.payoff {
            logit += model.weights[10 + i];
            let priority = (k.pair == pair, payoff[i]);
            if best.is_none_or(|b| priority > b) {
                best = Some(priority);
                plan = i;
            }
        }
    }
    (logit, plan)
}
fn probability(model: &Model, mut logit: f64, sum: u32, curve: Curve) -> f64 {
    let avg = sum as f64 / 46.;
    logit += model.weights[10 + P] * (avg - 3.);
    if let [slope, cap] = &model.weights[11 + P..] {
        logit -= slope * (cap - curve.mana()).max(0.);
    }
    1. / (1. + (-logit).exp())
}

// Each continuation is an independent pod, never a clone of the active pod.
// Replay identical openings for each pair, removing picks before packs wheel.
type Future = [[Option<CardId>; 42]; 10];
fn future(seed: u64) -> Future {
    let mut result = [[None; 42]; 10];
    for (p, &pair) in PAIRS.iter().enumerate() {
        let mut draft = Draft::new(Sampler(seed).pod());
        let mut bots = Bots::new(seed, Policy::Color);
        for slot in &mut result[p] {
            let pack = draft.pack(0).unwrap();
            let index = (0..pack.len())
                .filter(|&i| deck::eligible(pack[i], pair))
                .min_by_key(|&i| rank(pack[i], p, P));
            *slot = index.map(|i| pack[i]);
            bots.advance(&mut draft, index);
        }
    }
    result
}

/// Mean best projected deck value after taking each card in the pack.
fn project(search: Search, pack: &[CardId], pool: &[CardId], samples: &[Future]) -> [f64; 14] {
    let mut projections = [0.; 14];
    for sample in samples {
        let mut best = [0f64; 14];
        for (p, &pair) in PAIRS.iter().enumerate() {
            let mut list: Vec<_> = pool
                .iter()
                .copied()
                .filter(|&id| deck::eligible(id, pair))
                .chain(sample[p][pool.len() + 1..].iter().flatten().copied())
                .collect();
            list.sort_unstable_by_key(|&id| rank(id, p, P));
            if matches!(search, Search::Swap | Search::Local | Search::Curve) && list.len() >= 23 {
                let state =
                    Projected::prepare(search.model(), &mut list, p, search != Search::Swap);
                for (i, &id) in pack.iter().enumerate() {
                    let value = if deck::eligible(id, pair) {
                        state.upgrade(id).0
                    } else {
                        state.base
                    };
                    best[i] = best[i].max(value);
                }
                continue;
            }
            list.truncate(23);
            let base = score(search.model(), &list, p).0;
            for (i, &id) in pack.iter().enumerate() {
                let mut value = base;
                if deck::eligible(id, pair) {
                    let removed = if list.len() == 23 { list.pop() } else { None };
                    list.push(id);
                    let projected = score(search.model(), &list, p).0;
                    value = if removed.is_some() {
                        base.max(projected)
                    } else {
                        projected
                    };
                    list.pop();
                    list.extend(removed);
                }
                best[i] = best[i].max(value);
            }
        }
        for i in 0..pack.len() {
            projections[i] += best[i];
        }
    }
    let n = samples.len() as f64;
    projections.map(|x| x / n)
}

/// Highest projection, ties broken by the lower ALSA.
fn choose(
    search: Search,
    pack: &[CardId],
    pool: &[CardId],
    samples: &[Future],
) -> (usize, [f64; 14]) {
    let values = project(search, pack, pool, samples);
    highest(pack, values)
}

fn highest(pack: &[CardId], values: [f64; 14]) -> (usize, [f64; 14]) {
    let i = (0..pack.len())
        .min_by(|&a, &b| {
            values[b].total_cmp(&values[a]).then_with(|| {
                CARDS[pack[a] as usize]
                    .alsa
                    .cmp(&CARDS[pack[b] as usize].alsa)
            })
        })
        .unwrap();
    (i, values)
}

struct ResultDeck {
    deck: Deck,
    value: f64,
    plan: usize,
    pair: usize,
    mana: f64,
}

fn build(search: Search, pool: &[CardId; 42]) -> Option<ResultDeck> {
    if search == Search::Individual {
        return individual::build(pool);
    }
    let mut options = Vec::new();
    for (p, &pair) in PAIRS.iter().enumerate() {
        let mut list: Vec<_> = pool
            .iter()
            .copied()
            .filter(|&id| deck::eligible(id, pair))
            .collect();
        if list.len() < 23 {
            continue;
        }
        list.sort_unstable_by_key(|&id| rank(id, p, P));
        // Improve the actual scoring objective, including changes of main plan.
        let mut value = score(search.model(), &list[..23], p).0;
        loop {
            let mut change = None;
            for i in 0..23 {
                for j in 23..list.len() {
                    list.swap(i, j);
                    let v = score(search.model(), &list[..23], p).0;
                    list.swap(i, j);
                    if v > value {
                        value = v;
                        change = Some((i, j));
                    }
                }
            }
            let Some((i, j)) = change else { break };
            list.swap(i, j);
        }
        // Keep cheaper alternatives for mana-gate failures.
        loop {
            let spells = list[..23].try_into().unwrap();
            let (value, plan) = score(search.model(), &list[..23], p);
            options.push(ResultDeck {
                deck: Deck {
                    pair,
                    spells,
                    stats: deck::evaluate_deck(&spells, pair),
                },
                value,
                plan,
                pair: p,
                mana: 0.,
            });
            let mv = |i: usize| INFO[list[i] as usize].mv;
            let Some(j) = (23..list.len()).min_by_key(|&i| mv(i)) else {
                break;
            };
            let i = (0..23).max_by_key(|&i| mv(i)).unwrap();
            if mv(i) <= mv(j) {
                break;
            }
            list.swap(i, j);
        }
    }
    options.sort_by(|a, b| b.value.total_cmp(&a.value));
    for mut opt in options {
        opt.mana = tempo::mana_gate(&opt.deck, 2000);
        if opt.mana >= 6.5 {
            return Some(opt);
        }
    }
    None
}

fn draft(search: Search, seed: u64, samples: &[Future], verbose: bool) -> [CardId; 42] {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    let mut pool = [0; 42];
    let mut prior = prior::Prior::default();
    for step in 0..42 {
        let pick = if samples.is_empty() && search.uses_samples() {
            None
        } else {
            let pack = draft.pack(0).unwrap();
            let (i, value) = if search == Search::Individual {
                highest(pack, individual::project(pack, &pool[..step]).values)
            } else if search == Search::Empirical {
                highest(pack, empirical::project(pack, &pool[..step]).values())
            } else if search == Search::Prior {
                highest(pack, prior.evaluate(pack, &pool[..step]).map(|e| e.mean))
            } else {
                choose(search, pack, &pool[..step], samples)
            };
            if verbose {
                println!(
                    "P{}P{} [{:3}] {} projection={:.4}",
                    step / 14 + 1,
                    step % 14 + 1,
                    pack[i],
                    INFO[pack[i] as usize].name,
                    value[i]
                );
            }
            Some(i)
        };
        pool[step] = bots.advance(&mut draft, pick)[0];
    }
    pool
}

fn samples_for(search: Search, seed: u64, count: usize) -> Vec<Future> {
    if !search.uses_samples() {
        Vec::new()
    } else {
        continuations(seed, count)
    }
}

fn continuations(seed: u64, count: usize) -> Vec<Future> {
    let mut rng = Sampler(seed ^ 0x2934971c807ab54e);
    (0..count)
        .map(|_| future(rng.index(usize::MAX) as u64))
        .collect()
}

fn observation(line: &str) -> Result<(Vec<CardId>, Vec<CardId>), String> {
    let (pool, pack) = line.split_once('|').ok_or("Expected pool IDs | pack IDs")?;
    let parse = |s: &str| {
        s.split_whitespace()
            .map(|v| {
                v.parse::<CardId>()
                    .ok()
                    .filter(|&id| (id as usize) < INFO.len())
                    .ok_or_else(|| format!("Invalid ID: {v}"))
            })
            .collect::<Result<Vec<_>, _>>()
    };
    let (pool, pack) = (parse(pool)?, parse(pack)?);
    if pool.len() >= 42 || pack.len() != 14 - pool.len() % 14 {
        return Err("Expected 0..41 picks and matching pack size".into());
    }
    Ok((pool, pack))
}

pub fn recommend(
    search: Search,
    seed: u64,
    count: usize,
    input: impl std::io::BufRead,
) -> Result<(), String> {
    let samples = samples_for(search, seed, count);
    let mut prior = prior::Prior::default();
    for row in input.lines() {
        let (pool, pack) = observation(&row.map_err(|e| e.to_string())?)?;
        if search == Search::Individual {
            let projection = individual::project(&pack, &pool);
            let (i, values) = highest(&pack, projection.values);
            println!(
                r#"{{"card_id":{},"index":{},"projections":{:?},"pair":"{}","unit":"expected_logit"}}"#,
                pack[i],
                i,
                &values[..pack.len()],
                MODEL.pairs[projection.pairs[i]]
            );
            continue;
        }
        if search == Search::Empirical {
            let projection = empirical::project(&pack, &pool);
            let (i, _) = highest(&pack, projection.values());
            projection.report(i, &pack, &pool);
            continue;
        }
        if search == Search::Prior {
            let estimates = prior.evaluate(&pack, &pool);
            let (i, values) = highest(&pack, estimates.map(|e| e.mean));
            let e = estimates[i];
            println!(
                r#"{{"card_id":{},"index":{},"projections":{:?},"pair":"{}","levels":{:?},"sizes":{:?}}}"#,
                pack[i],
                i,
                &values[..pack.len()],
                MODEL.pairs[e.pair],
                e.scores,
                e.sizes
            );
            continue;
        }
        let (i, values) = choose(search, &pack, &pool, &samples);
        println!(
            "{{\"card_id\":{},\"index\":{},\"projections\":{:?}}}",
            pack[i],
            i,
            &values[..pack.len()]
        );
    }
    Ok(())
}

pub fn run(search: Search, seed: u64, pods: u32, samples: usize, bench: bool) {
    let samples = if search.uses_samples() { samples } else { 0 };
    let mut all_colors = [0u32; 10];
    let mut all_plans = [[0u32; P + 1]; 10];
    let mut valid = [0; 2];
    let mut sums = [0.; 2];
    let mut better = [0; 2];
    let mut paired = 0;
    let mut colors = [[0u32; 10]; 2];
    let mut alsa = [0.; 2];
    for i in 0..pods {
        let s = seed.wrapping_add(i as u64);
        let futures = samples_for(search, s, samples);
        let opt = build(search, &draft(search, s, &futures, !bench));
        if !bench {
            if let Some(r) = opt {
                let plan = MODEL.plans.get(r.plan).map_or("all", |k| k.name);
                if search == Search::Individual {
                    println!(
                        "{} individual estimate={:.5} mana={:.4}",
                        MODEL.pairs[r.pair], r.value, r.mana
                    );
                } else {
                    println!(
                        "{} {} balanced estimate={:.5} mana={:.4}",
                        MODEL.pairs[r.pair], plan, r.value, r.mana
                    );
                }
                r.deck.print()
            } else if search == Search::Individual {
                println!("No two-color pool with 23 spells");
            } else {
                println!("No two-color deck passed the curve gate");
            }
            return;
        }
        if let Some(d) = &opt {
            all_colors[d.pair] += 1;
            all_plans[d.pair][d.plan] += 1;
        }
        let base = build(search, &draft(Search::Curve, s, &[], false));
        valid[0] += u32::from(base.is_some());
        valid[1] += u32::from(opt.is_some());
        if let (Some(a), Some(b)) = (base, opt) {
            paired += 1;
            for (ix, d) in [&a, &b].into_iter().enumerate() {
                colors[ix][d.pair] += 1;
                alsa[ix] += d.deck.stats.mean_alsa();
            }
            sums[0] += a.value;
            sums[1] += b.value;
            better[0] += u32::from(a.value > b.value);
            better[1] += u32::from(b.value > a.value);
        }
    }
    println!(
        "pods={pods} samples={samples} valid(alsa-color,max)={valid:?} paired={paired} higher={better:?}"
    );
    println!(
        "all valid max colors {:?} counts={all_colors:?}",
        MODEL.pairs
    );
    for (p, row) in all_plans.iter().enumerate() {
        if search == Search::Individual || all_colors[p] == 0 {
            continue;
        }
        print!("{}", MODEL.pairs[p]);
        for (k, &count) in row.iter().enumerate() {
            if count > 0 {
                print!(
                    " {}={count}",
                    MODEL.plans.get(k).map_or("none", |plan| plan.name)
                );
            }
        }
        println!();
    }
    if paired > 0 {
        println!(
            "colors {:?} counts={colors:?} mean ALSA={:?}",
            MODEL.pairs,
            alsa.map(|x| x / paired as f64)
        );
        println!(
            "mean estimate(alsa-color,max)={:.5},{:.5}",
            sums[0] / paired as f64,
            sums[1] / paired as f64
        );
    }
}

pub fn compare(start: u64, pods: u32, count: usize, search: Search, audit: bool) {
    let suffix = if audit {
        ",local,curve,mv1,mv2,mv3,mv4,mv5,mv6"
    } else {
        ""
    };
    println!("seed,search,value,pair,mana,micros{suffix}");
    for n in 0..pods {
        let seed = start.wrapping_add(n as u64);
        let time = std::time::Instant::now();
        let samples = samples_for(search, seed, count);
        let result = build(search, &draft(search, seed, &samples, false));
        let elapsed = time.elapsed().as_micros();
        let (v, p, m) = result
            .as_ref()
            .map_or((-1., "-", 0.), |r| (r.value, MODEL.pairs[r.pair], r.mana));
        print!("{seed},{search:?},{v},{p},{m},{elapsed}");
        if audit {
            if let Some(r) = result {
                let ids = &r.deck.spells;
                let mut bins = Curve::default();
                for &id in ids {
                    bins.add(id);
                }
                print!(
                    ",{},{}",
                    score(&MODEL, ids, r.pair).0,
                    score(&CURVE_MODEL, ids, r.pair).0
                );
                for n in bins.0 {
                    print!(",{n}");
                }
            } else {
                print!(",,,,,,,,");
            }
        }
        println!();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn penalty_stops_at_cap_and_local_ignores_mana() {
        let slow = Curve([2, 2, 16, 3, 0, 0]);
        let fast = Curve([3, 9, 7, 3, 1, 0]);
        let other = Curve([4, 11, 4, 3, 1, 0]);
        let score_for = |model: &Model, c| probability(model, 0., 138, c);
        assert_eq!(score_for(&MODEL, slow), 0.5);
        assert!(score_for(&CURVE_MODEL, slow) < 0.5);
        assert_eq!(score_for(&CURVE_MODEL, fast), 0.5);
        assert_eq!(score_for(&CURVE_MODEL, other), 0.5);
    }

    #[test]
    fn validate_observation() {
        assert!(observation("| 0 1 2 3 4 5 6 7 8 9 10 11 12 13").is_ok());
        assert!(observation("0 | 1").is_err());
        assert!(observation("| 999").is_err());
    }

    #[test]
    fn same_seed_and_legal_build() {
        let samples = continuations(42, 8);
        let pool = draft(Search::Legacy, 42, &samples, false);
        assert_eq!(pool, draft(Search::Legacy, 42, &samples, false));
        let d = build(Search::Local, &pool).unwrap();
        assert_eq!(d.value, score(&MODEL, &d.deck.spells, d.pair).0);
        assert!(d.mana >= 6.5);
        let mut unused = pool.to_vec();
        for id in d.deck.spells {
            assert!(deck::eligible(id, d.deck.pair));
            unused.swap_remove(unused.iter().position(|&x| x == id).unwrap());
        }
        assert_eq!(d.deck.stats.lands().iter().sum::<i32>(), 17);
        assert!(build(Search::Local, &[147; 42]).is_none());
    }
}

#[cfg(test)]
mod search_tests {
    use super::*;
    #[test]
    fn shared_futures_and_monotone_upgrade() {
        let f = continuations(1, 2);
        let pack = Sampler(1).pod()[0][0];
        for method in [Search::Swap, Search::Local] {
            let short = [[[None; 42]; 10]];
            assert_eq!(
                project(method, &pack, &[], &short),
                project(Search::Ranked, &pack, &[], &short)
            );
            let (i, v) = choose(method, &pack, &[], &f);
            assert!(i < pack.len());
            assert!(v.iter().all(|x| x.is_finite()));
        }
        let ranked = project(Search::Ranked, &pack, &[], &f);
        let swapped = project(Search::Swap, &pack, &[], &f);
        assert!(ranked.iter().zip(swapped).all(|(&a, b)| a <= b));
    }
}
