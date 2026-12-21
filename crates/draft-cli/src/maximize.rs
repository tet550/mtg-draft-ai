//! Seat zero maximizes estimated deck value over independent continuations.
pub mod audit;
use crate::{
    bot::{Bots, CARDS, Policy},
    deck::{self, Deck, INFO},
    tempo,
    trk::Sampler,
};
use draft_core::{CardId, Draft};
use std::sync::LazyLock;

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
static MODEL: LazyLock<Model> = LazyLock::new(|| {
    let mut rows = include_str!("../../../data/trk/pick_model.txt").lines();
    let pairs = rows.next().unwrap().split_whitespace().collect();
    let weights = rows
        .next()
        .unwrap()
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
});

#[derive(Clone, Copy, PartialEq)]
pub enum Scoring {
    Original,
    Common,
    Shrunk,
    Residual,
    Calibrated,
    Half,
}

#[derive(Clone, Copy, Default)]
struct Group {
    base: f64,
    mean: f64,
    sd: f64,
    slope: f64,
}

struct Relative {
    common: f64,
    groups: [[Group; P + 1]; 10],
}

static RELATIVE: LazyLock<Relative> = LazyLock::new(|| {
    let mut lines = include_str!("../../../data/trk/pick_relative.txt").lines();
    let common = lines.next().unwrap().parse().unwrap();
    let mut groups = [[Group::default(); P + 1]; 10];
    for line in lines {
        let fields: Vec<_> = line.split_whitespace().collect();
        let p = MODEL.pairs.iter().position(|&c| c == fields[0]).unwrap();
        let group = Group {
            base: fields[3].parse().unwrap(),
            mean: fields[4].parse().unwrap(),
            sd: fields[5].parse().unwrap(),
            slope: fields[7].parse().unwrap(),
        };
        match fields[1] {
            "*" => groups[p].fill(group),
            "none" => groups[p][P] = group,
            name => groups[p][MODEL.plans.iter().position(|k| k.name == name).unwrap()] = group,
        }
    }
    assert!(groups.iter().flatten().all(|g| g.sd > 0.));
    Relative { common, groups }
});

const TRK_CARD_COUNT: usize = 341;

struct Residual {
    // Pair-major, then plan. Last plan is the unclassified fallback.
    groups: Vec<[f64; 2]>,
    // Raw plan grades, four prior adjustments, four fitted corrections.
    cards: Vec<[f64; P + 1 + 8]>,
}

static RESIDUAL: LazyLock<Residual> = LazyLock::new(|| {
    fn parse<const N: usize>(line: &str) -> [f64; N] {
        let mut iter = line.split_whitespace();
        let row = std::array::from_fn(|_| iter.next().unwrap().parse::<f64>().unwrap());
        assert!(iter.next().is_none() && row.iter().all(|x| x.is_finite()));
        row
    }
    let mut lines = include_str!("../../../data/trk/pick_residual.txt").lines();
    let groups = lines
        .by_ref()
        .take(PAIRS.len() * (P + 1))
        .map(parse)
        .collect();
    let cards: Vec<_> = lines.map(parse).collect();
    assert_eq!(cards.len(), CARDS.len());
    assert_eq!(cards.len(), TRK_CARD_COUNT);
    Residual { groups, cards }
});

impl Residual {
    fn value(&self, list: &[CardId], pair: usize, plan: usize) -> f64 {
        let [base, scale] = self.groups[pair * (P + 1) + plan];
        let mut counts = [0u8; TRK_CARD_COUNT];
        let mut grades = 0.;
        let mut delta = 0.;
        for &id in list {
            let card = &self.cards[id as usize];
            let count = &mut counts[id as usize];
            let slot = usize::from((*count).min(3));
            *count += 1;
            grades += card[plan] + card[P + 1 + slot];
            delta += card[P + 5 + slot];
        }
        // Keep the same 23-slot denominator for incomplete projections.
        (base + scale * grades / 23. + delta).clamp(0., 1.)
    }
}

type Curve = Vec<(f64, f64)>;

static CALIBRATION: LazyLock<[Curve; 10]> = LazyLock::new(|| {
    let mut curves: [Curve; 10] = std::array::from_fn(|_| Vec::new());
    for line in include_str!("../../../data/trk/pick_calibration.txt").lines() {
        let mut fields = line.split_whitespace();
        let key = fields.next().unwrap();
        let pair = MODEL.pairs.iter().position(|name| *name == key).unwrap();
        let x: f64 = fields.next().unwrap().parse().unwrap();
        let y: f64 = fields.next().unwrap().parse().unwrap();
        assert!(fields.next().is_none() && x.is_finite() && y.is_finite());
        let curve = &mut curves[pair];
        assert!(curve.last().is_none_or(|&(a, b)| a < x && b < y));
        curve.push((x, y));
    }
    assert!(curves.iter().all(|curve| curve.len() >= 2));
    curves
});

// Match scripts/calibrate_pick.py. The upper tail retains a positive
// slope so an upgrade still matters after crossing the last knot.
fn calibrate(pair: usize, score: f64) -> f64 {
    let curve = &CALIBRATION[pair];
    let i = curve.partition_point(|&(x, _)| x < score);
    let result = if i == 0 {
        curve[0].1 + (score - curve[0].0)
    } else {
        let (a, b) = curve[i - 1];
        let slope = curve.get(i).map_or(0.25, |&(x, y)| (y - b) / (x - a));
        b + slope * (score - a)
    };
    result.clamp(0., 1.)
}

fn rank(method: Scoring, id: CardId, pair: usize, plan: usize) -> (i32, i32, CardId) {
    let value = if matches!(
        method,
        Scoring::Residual | Scoring::Calibrated | Scoring::Half
    ) {
        let model = &*RESIDUAL;
        let c = &model.cards[id as usize];
        let scale = model.groups[pair * (P + 1) + plan][1];
        ((scale * c[plan] / 23. + c[P + 5]) * 1e7).round() as i32
    } else {
        i32::from(MODEL.cards[id as usize].grade[plan][pair])
    };
    (-value, CARDS[id as usize].alsa, id)
}

fn score(method: Scoring, list: &[CardId], pair: usize) -> (f64, usize) {
    let model = &*MODEL;
    let mut source = [0u8; P];
    let mut payoff = [0u8; P];
    let mut types = 0;
    for &id in list {
        let c = &model.cards[id as usize];
        types |= c.types;
        for (mut bits, counts) in [(c.source, &mut source), (c.payoff, &mut payoff)] {
            while bits != 0 {
                counts[bits.trailing_zeros() as usize] += 1;
                bits &= bits - 1;
            }
        }
    }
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
    if matches!(
        method,
        Scoring::Residual | Scoring::Calibrated | Scoring::Half
    ) {
        let raw = RESIDUAL.value(list, pair, plan);
        let value = match method {
            Scoring::Calibrated => calibrate(pair, raw),
            Scoring::Half => (raw + calibrate(pair, raw)) * 0.5,
            _ => raw,
        };
        return (value, plan);
    }
    // Missing spells occupy zero-value slots; never emit an incomplete deck.
    let sum: u32 = list
        .iter()
        .map(|&id| model.cards[id as usize].grade[plan][pair] as u32)
        .sum();
    let avg = sum as f64 / 46.;
    if method != Scoring::Original {
        let g = RELATIVE.groups[pair][plan];
        let alpha = if method == Scoring::Shrunk {
            g.slope
        } else {
            RELATIVE.common
        };
        return (
            (g.base * (1. + alpha * (avg - g.mean) / g.sd)).clamp(0., 1.),
            plan,
        );
    }
    logit += model.weights[10 + P] * (avg - 3.);
    (1. / (1. + (-logit).exp()), plan)
}

// Each continuation is an independent pod, never a clone of the active pod.
// Replay identical openings for each pair, removing picks before packs wheel.
type Future = [[Option<CardId>; 42]; 10];
fn future(method: Scoring, seed: u64) -> Future {
    let mut result = [[None; 42]; 10];
    for (p, &pair) in PAIRS.iter().enumerate() {
        let mut draft = Draft::new(Sampler(seed).pod());
        let mut bots = Bots::new(seed, Policy::Color);
        for slot in &mut result[p] {
            let pack = draft.pack(0).unwrap();
            let index = (0..pack.len())
                .filter(|&i| deck::eligible(pack[i], pair))
                .min_by_key(|&i| rank(method, pack[i], p, P));
            *slot = index.map(|i| pack[i]);
            bots.advance(&mut draft, index);
        }
    }
    result
}

fn choose(
    method: Scoring,
    pack: &[CardId],
    pool: &[CardId],
    samples: &[Future],
) -> (usize, [f64; 14]) {
    let mut totals = [0.; 14];
    for sample in samples {
        let mut best = [0f64; 14];
        for (p, &pair) in PAIRS.iter().enumerate() {
            let mut list: Vec<_> = pool
                .iter()
                .copied()
                .filter(|&id| deck::eligible(id, pair))
                .chain(sample[p][pool.len() + 1..].iter().flatten().copied())
                .collect();
            list.sort_unstable_by_key(|&id| rank(method, id, p, P));
            list.truncate(23);
            let base = score(method, &list, p).0;
            for (i, &id) in pack.iter().enumerate() {
                let mut value = base;
                if deck::eligible(id, pair) {
                    let removed = if list.len() == 23 { list.pop() } else { None };
                    list.push(id);
                    let projected = score(method, &list, p).0;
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
        for (total, x) in totals.iter_mut().zip(best) {
            *total += x;
        }
    }
    let i = (0..pack.len())
        .min_by(|&a, &b| {
            totals[b].total_cmp(&totals[a]).then_with(|| {
                CARDS[pack[a] as usize]
                    .alsa
                    .cmp(&CARDS[pack[b] as usize].alsa)
            })
        })
        .unwrap();
    (i, totals.map(|x| x / samples.len() as f64))
}

struct ResultDeck {
    deck: Deck,
    value: f64,
    plan: usize,
    pair: usize,
    mana: f64,
}
fn build(method: Scoring, pool: &[CardId; 42]) -> Option<ResultDeck> {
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
        list.sort_unstable_by_key(|&id| rank(method, id, p, P));
        // Improve the actual scoring objective, including changes of main plan.
        let mut value = score(method, &list[..23], p).0;
        loop {
            let mut change = None;
            for i in 0..23 {
                for j in 23..list.len() {
                    list.swap(i, j);
                    let v = score(method, &list[..23], p).0;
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
            let (value, plan) = score(method, &list[..23], p);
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

fn draft(method: Scoring, seed: u64, samples: &[Future], verbose: bool) -> [CardId; 42] {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    let mut pool = [0; 42];
    for step in 0..42 {
        let pick = if samples.is_empty() {
            None
        } else {
            let pack = draft.pack(0).unwrap();
            let (i, value) = choose(method, pack, &pool[..step], samples);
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

fn continuations(method: Scoring, seed: u64, count: usize) -> Vec<Future> {
    let mut rng = Sampler(seed ^ 0x2934971c807ab54e);
    (0..count)
        .map(|_| future(method, rng.index(usize::MAX) as u64))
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
    method: Scoring,
    seed: u64,
    count: usize,
    compare: bool,
    input: impl std::io::BufRead,
) -> Result<(), String> {
    let samples = continuations(method, seed, count);
    for row in input.lines() {
        let (pool, pack) = observation(&row.map_err(|e| e.to_string())?)?;
        let (i, values) = choose(method, &pack, &pool, &samples);
        if compare {
            let (alsa, color) = crate::bot::replay_weights(&pool, &pack);
            let (j, v) = choose(Scoring::Shrunk, &pack, &pool, &samples);
            println!(
                "{{\"alsa\":{alsa:?},\"color\":{color:?},\"original\":{},\"shrink\":{},\"values\":{:?}}}",
                pack[i],
                pack[j],
                &v[..pack.len()]
            );
            continue;
        }
        println!(
            "{{\"card_id\":{},\"index\":{},\"projections\":{:?}}}",
            pack[i],
            i,
            &values[..pack.len()]
        );
    }
    Ok(())
}

pub fn run(method: Scoring, seed: u64, pods: u32, samples: usize, bench: bool) {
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
        let futures = continuations(method, s, samples);
        let opt = build(method, &draft(method, s, &futures, !bench));
        if !bench {
            if let Some(r) = opt {
                let plan = MODEL.plans.get(r.plan).map_or("all", |k| k.name);
                println!(
                    "{} {} balanced estimate={:.5} mana={:.4}",
                    MODEL.pairs[r.pair], plan, r.value, r.mana
                );
                r.deck.print()
            } else {
                println!("No two-color deck passed the curve gate");
            }
            return;
        }
        if let Some(d) = &opt {
            all_colors[d.pair] += 1;
            all_plans[d.pair][d.plan] += 1;
        }
        let base = build(method, &draft(method, s, &[], false));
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
        if all_colors[p] == 0 {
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

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn relative_group_and_fallback() {
        let wr = RELATIVE.groups[2];
        assert_eq!(MODEL.plans[8].name, "power8");
        assert!(wr[8].slope < RELATIVE.common);
        assert!(wr[P].slope > RELATIVE.common);
        assert_eq!(wr[0].mean, wr[1].mean);
        assert_ne!(wr[0].mean, wr[8].mean);
        let list = [173; 23];
        for (method, alpha) in [
            (Scoring::Common, RELATIVE.common),
            (Scoring::Shrunk, wr[P].slope),
        ] {
            let (v, k) = score(method, &list, 2);
            assert_eq!(k, P);
            let expected = wr[P].base * (1. + alpha * (4.5 - wr[P].mean) / wr[P].sd);
            assert!((v - expected).abs() < 1e-9);
        }
    }

    #[test]
    fn residual_matches_python_and_is_order_invariant() {
        let mut deck = [
            18, 19, 20, 20, 43, 54, 102, 130, 130, 156, 162, 208, 240, 240, 252, 252, 264, 276,
            290, 298, 302, 310, 334,
        ];
        for _ in 0..2 {
            let (v, plan) = score(Scoring::Residual, &deck, 7);
            assert_eq!(MODEL.plans[plan].name, "sacrifice");
            assert!((v - 0.6040812710611537).abs() < 1e-9);
            deck.reverse();
        }
    }

    #[test]
    fn calibrated_matches_python_and_preserves_rank() {
        assert!((calibrate(6, 0.70) - 0.6420954147228342).abs() < 1e-12);
        assert!((calibrate(7, 0.65) - 0.6431581180474687).abs() < 1e-12);
        for pair in 0..PAIRS.len() {
            for i in 0..1000 {
                let x = i as f64 / 1000.;
                assert!(calibrate(pair, x) <= calibrate(pair, x + 0.001));
            }
            let spells = [209; 23];
            let (p, plan) = score(Scoring::Residual, &spells, pair);
            assert_eq!(
                score(Scoring::Half, &spells, pair),
                ((p + calibrate(pair, p)) * 0.5, plan)
            );
            assert_eq!(
                score(Scoring::Calibrated, &spells, pair),
                (calibrate(pair, p), plan)
            );
        }
    }

    #[test]
    fn residual_reuses_last_slot() {
        let m = &*RESIDUAL;
        // Use a filled pool so the lower probability clamp is inactive.
        let mut deck = [209; 23];
        deck[17..].fill(162);
        let v = |n: usize| m.value(&deck[..17 + n], 7, P);
        assert!((v(2) - v(1) - (v(1) - v(0))).abs() > 1e-5);
        assert!((v(6) - v(5) - (v(4) - v(3))).abs() < 1e-10);
    }

    #[test]
    fn validate_observation() {
        assert!(observation("| 0 1 2 3 4 5 6 7 8 9 10 11 12 13").is_ok());
        assert!(observation("0 | 1").is_err());
        assert!(observation("| 999").is_err());
        assert!(observation("invalid").is_err());
    }

    #[test]
    fn values_respect_color_and_plan() {
        let spell = &MODEL.cards[2];
        assert_eq!(MODEL.pairs[5], "UR");
        assert_eq!(spell.grade[P][5], 5);
        assert_eq!(spell.grade[6][5], 9);
        assert_eq!(spell.grade[P][9], 4);
    }

    #[test]
    fn take_upgrade_not_duplicate_or_land() {
        let (best, v) = choose(
            Scoring::Original,
            &[147, 183, 183],
            &[260; 22],
            &[[[None; 42]; 10]],
        );
        assert!(best == 1 || best == 2);
        assert!(v[best] > v[0]);
        assert_eq!(v[1], v[2]);
    }

    #[test]
    fn same_seed_and_legal_build() {
        let samples = continuations(Scoring::Original, 42, 8);
        let pool = draft(Scoring::Original, 42, &samples, false);
        assert_eq!(pool, draft(Scoring::Original, 42, &samples, false));
        let d = build(Scoring::Original, &pool).unwrap();
        assert!((d.value - 0.63204).abs() < 0.00001);
        assert!(d.mana >= 6.5);
        let mut unused = pool.to_vec();
        for id in d.deck.spells {
            assert!(deck::eligible(id, d.deck.pair));
            unused.swap_remove(unused.iter().position(|&x| x == id).unwrap());
        }
        assert_eq!(d.deck.stats.lands().iter().sum::<i32>(), 17);
        assert!(build(Scoring::Original, &[147; 42]).is_none());
    }
}
