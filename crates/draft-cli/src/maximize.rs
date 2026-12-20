//! Seat zero maximizes estimated deck value over independent continuations.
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

fn rank(id: CardId, pair: usize, plan: usize) -> (u8, i32, CardId) {
    (
        10 - MODEL.cards[id as usize].grade[plan][pair],
        CARDS[id as usize].alsa,
        id,
    )
}

fn score(list: &[CardId], pair: usize) -> (f64, usize) {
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
    // Missing spells occupy zero-value slots; never emit an incomplete deck.
    let sum: u32 = list
        .iter()
        .map(|&id| model.cards[id as usize].grade[plan][pair] as u32)
        .sum();
    logit += model.weights[10 + P] * (sum as f64 / 46. - 3.);
    (1. / (1. + (-logit).exp()), plan)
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

fn choose(pack: &[CardId], pool: &[CardId], samples: &[Future]) -> (usize, [f64; 14]) {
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
            list.sort_unstable_by_key(|&id| rank(id, p, P));
            list.truncate(23);
            let base = score(&list, p).0;
            for (i, &id) in pack.iter().enumerate() {
                let mut value = base;
                if deck::eligible(id, pair) {
                    let removed = if list.len() == 23 { list.pop() } else { None };
                    list.push(id);
                    let projected = score(&list, p).0;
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
fn build(pool: &[CardId; 42]) -> Option<ResultDeck> {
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
        let mut value = score(&list[..23], p).0;
        loop {
            let mut change = None;
            for i in 0..23 {
                for j in 23..list.len() {
                    list.swap(i, j);
                    let v = score(&list[..23], p).0;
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
            let (value, plan) = score(&list[..23], p);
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

fn draft(seed: u64, samples: &[Future], verbose: bool) -> [CardId; 42] {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    let mut pool = [0; 42];
    for step in 0..42 {
        let pick = if samples.is_empty() {
            None
        } else {
            let pack = draft.pack(0).unwrap();
            let (i, value) = choose(pack, &pool[..step], samples);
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

pub fn recommend(seed: u64, count: usize, input: impl std::io::BufRead) -> Result<(), String> {
    let samples = continuations(seed, count);
    for row in input.lines() {
        let (pool, pack) = observation(&row.map_err(|e| e.to_string())?)?;
        let (i, values) = choose(&pack, &pool, &samples);
        println!(
            "{{\"card_id\":{},\"index\":{},\"projections\":{:?}}}",
            pack[i],
            i,
            &values[..pack.len()]
        );
    }
    Ok(())
}

pub fn run(seed: u64, pods: u32, samples: usize, bench: bool) {
    let mut valid = [0; 2];
    let mut sums = [0.; 2];
    let mut better = [0; 2];
    let mut paired = 0;
    let mut colors = [[0u32; 10]; 2];
    let mut alsa = [0.; 2];
    for i in 0..pods {
        let s = seed.wrapping_add(i as u64);
        let futures = continuations(s, samples);
        let opt = build(&draft(s, &futures, !bench));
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
        let base = build(&draft(s, &[], false));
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
        let (best, v) = choose(&[147, 183, 183], &[260; 22], &[[[None; 42]; 10]]);
        assert!(best == 1 || best == 2);
        assert!(v[best] > v[0]);
        assert_eq!(v[1], v[2]);
    }

    #[test]
    fn same_seed_and_legal_build() {
        let samples = continuations(42, 8);
        let pool = draft(42, &samples, false);
        assert_eq!(pool, draft(42, &samples, false));
        let d = build(&pool).unwrap();
        assert!((d.value - 0.66208).abs() < 0.00001);
        assert!(d.mana >= 6.5);
        let mut unused = pool.to_vec();
        for id in d.deck.spells {
            assert!(deck::eligible(id, d.deck.pair));
            unused.swap_remove(unused.iter().position(|&x| x == id).unwrap());
        }
        assert_eq!(d.deck.stats.lands().iter().sum::<i32>(), 17);
        assert!(build(&[147; 42]).is_none());
    }
}
