//! Seat zero's best deck when every pack is known and the other seats always
//! take the card with the highest measured take rate (bot policy `rate`).
//!
//! Seat zero takes one card per pick, so its pool is limited by which cards
//! wheel: each of its first eight packs of a round yields one card at the
//! first visit and, for the first six, one more when it returns. The search
//! starts from exact DP solutions per main plan, climbs, and anneals the
//! leading candidates. It is a heuristic, so the result is a lower bound on
//! the true maximum.
use super::{projection::Projected, *};
use crate::bot::top_rate;
use std::collections::VecDeque;

// DP: up to ROUNDS curve linearizations per main plan. Annealing: candidates
// within MARGIN of the best, at most KEEP per pair and main plan, get RUNS
// runs of MOVES single replacements; then the LEADERS best get RUNS runs of
// LONG. Runs alternate between grading as the candidate's main plan, minus
// GAP per source or payoff card it lacks, and grading as is. The temperature
// cools geometrically from HOT to COLD (win-estimate units).
const ROUNDS: usize = 6;
const MARGIN: f64 = 0.03;
const KEEP: usize = 3;
const RUNS: usize = 4;
const MOVES: usize = 30_000;
const LEADERS: usize = 4;
const LONG: usize = 100_000;
const HOT: f64 = 0.01;
const COLD: f64 = 0.0002;
const GAP: f64 = 0.02;

/// A pack at one of seat zero's first eight picks of a round, with the
/// ordered (first pick, wheel pick) pairs if it returns at pick + 8.
struct Visit {
    step: usize,
    pack: Vec<CardId>,
    pairs: Vec<[CardId; 2]>,
}

impl Visit {
    fn fits(&self, ids: &[CardId]) -> bool {
        match ids {
            [] | [_] => true,
            &[a, b] => self.pairs.contains(&[a, b]) || self.pairs.contains(&[b, a]),
            _ => false,
        }
    }
}

// What returns at pick + 8 after seat zero takes pack[i] at this pick.
fn wheel(pack: &[CardId], i: usize, pick: usize) -> Vec<CardId> {
    let mut rest = pack.to_vec();
    rest.swap_remove(i);
    for later in pick + 1..pick + 8 {
        rest.swap_remove(top_rate(&rest, later));
    }
    rest
}

// Seat zero's own picks never change the packs it has yet to see, so one
// replay fixes every first visit. Only the wheels depend on its choice.
fn visits(seed: u64) -> Vec<Visit> {
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Rate);
    let mut result = Vec::new();
    while let Some(pack) = draft.pack(0) {
        let step = draft.step();
        if step % 14 < 8 {
            let mut pairs = Vec::new();
            if step % 14 < 6 {
                for i in 0..pack.len() {
                    pairs.extend(wheel(pack, i, step % 14).into_iter().map(|b| [pack[i], b]));
                }
            }
            pairs.sort_unstable();
            pairs.dedup();
            result.push(Visit {
                step,
                pack: pack.to_vec(),
                pairs,
            });
        }
        bots.advance(&mut draft, Some(0));
    }
    result
}

/// (visit, card) of each spell.
type Slots = Vec<(usize, CardId)>;
/// (position, new slot) of each spell a move changes.
type Moves = Vec<(usize, (usize, CardId))>;

/// Everything seat zero could take toward one color pair.
struct Space<'a> {
    visits: &'a [Visit],
    model: &'static Model,
    p: usize,
    // Eligible IDs, the visits offering each, and each visit's feasible sets.
    ids: Vec<CardId>,
    homes: Vec<Vec<usize>>,
    options: Vec<Vec<Vec<CardId>>>,
}

impl<'a> Space<'a> {
    fn new(visits: &'a [Visit], p: usize) -> Self {
        let pair = PAIRS[p];
        let mut ids: Vec<_> = visits
            .iter()
            .flat_map(|t| t.pack.iter().copied())
            .filter(|&id| deck::eligible(id, pair))
            .collect();
        ids.sort_unstable();
        ids.dedup();
        let homes = ids
            .iter()
            .map(|&id| {
                (0..visits.len())
                    .filter(|&t| visits[t].pack.contains(&id))
                    .collect()
            })
            .collect();
        let options = visits
            .iter()
            .map(|visit| {
                let mut sets: Vec<Vec<CardId>> = visit
                    .pack
                    .iter()
                    .filter(|&&id| deck::eligible(id, pair))
                    .map(|&id| vec![id])
                    .collect();
                for &[a, b] in &visit.pairs {
                    if deck::eligible(a, pair) && deck::eligible(b, pair) {
                        sets.push(vec![a.min(b), a.max(b)]);
                    }
                }
                sets.sort_unstable();
                sets.dedup();
                sets
            })
            .collect();
        Self {
            visits,
            model: Search::Curve.model(),
            p,
            ids,
            homes,
            options,
        }
    }

    fn score(&self, deck: &[(usize, CardId)]) -> (f64, usize) {
        let ids: Vec<_> = deck.iter().map(|d| d.1).collect();
        score(self.model, &ids, self.p)
    }

    fn fits_with(&self, deck: &Slots, visit: usize, skip: &[usize], id: CardId) -> bool {
        let mut ids: Vec<_> = (0..deck.len())
            .filter(|i| deck[*i].0 == visit && !skip.contains(i))
            .map(|i| deck[i].1)
            .collect();
        ids.push(id);
        self.visits[visit].fits(&ids)
    }

    // Replace deck[out] by `id`. If no pack offering `id` has room, evict a
    // card that fits elsewhere, breadth first, using each pack at most once.
    fn realize(&self, deck: &Slots, out: usize, id: CardId) -> Option<Moves> {
        let homes = |x: CardId| &self.homes[self.ids.binary_search(&x).unwrap()];
        // (position, new slot, parent node)
        let mut nodes: Vec<(usize, (usize, CardId), usize)> = Vec::new();
        let mut queue = VecDeque::from([(id, out, usize::MAX)]);
        let mut used = vec![false; self.visits.len()];
        while let Some((card, position, parent)) = queue.pop_front() {
            let open = homes(card)
                .iter()
                .find(|&&t| !used[t] && self.fits_with(deck, t, &[out], card));
            if let Some(&t) = open {
                let mut moves = vec![(position, (t, card))];
                let mut node = parent;
                while node != usize::MAX {
                    let (position, slot, up) = nodes[node];
                    moves.push((position, slot));
                    node = up;
                }
                return Some(moves);
            }
            for &t in homes(card) {
                if used[t] {
                    continue;
                }
                used[t] = true;
                for q in (0..deck.len()).filter(|&q| q != out && deck[q].0 == t) {
                    if self.fits_with(deck, t, &[out, q], card) {
                        nodes.push((position, (t, card), parent));
                        queue.push_back((deck[q].1, q, nodes.len() - 1));
                    }
                }
            }
        }
        None
    }

    // Best single replacement until none improves the score.
    fn climb(&self, deck: &mut Slots) -> f64 {
        loop {
            let ids: Vec<_> = deck.iter().map(|d| d.1).collect();
            let state = Projected::new(self.model, &ids, self.p);
            let mut best = state.base;
            let mut change = None;
            for (out, &old) in ids.iter().enumerate() {
                for &id in &self.ids {
                    let value = state.replace(old, id);
                    if value > best
                        && let Some(moves) = self.realize(deck, out, id)
                    {
                        best = value;
                        change = Some(moves);
                    }
                }
            }
            let Some(moves) = change else { return best };
            for (i, slot) in moves {
                deck[i] = slot;
            }
        }
    }

    // Simulated annealing over single replacements with geometric cooling,
    // graded as if `plan` were the main plan unless it is P. Keeps the deck
    // with the best true score seen; feasibility is checked only on acceptance.
    fn anneal(&self, deck: &mut Slots, rng: &mut Sampler, plan: usize, moves: usize) {
        let forced = (plan < P).then_some((plan, GAP));
        let mut ids: Vec<_> = deck.iter().map(|d| d.1).collect();
        let mut state = Projected::new(self.model, &ids, self.p);
        let mut current = state.replace_as(ids[0], ids[0], forced);
        let mut best = (state.base, deck.clone());
        for step in 0..moves {
            let temp = HOT * (COLD / HOT).powf(step as f64 / moves as f64);
            let out = rng.index(ids.len());
            let id = self.ids[rng.index(self.ids.len())];
            let next = state.replace_as(ids[out], id, forced);
            let unit = rng.index(1 << 53) as f64 / (1u64 << 53) as f64;
            if next < current && unit >= ((next - current) / temp).exp() {
                continue;
            }
            let Some(changes) = self.realize(deck, out, id) else {
                continue;
            };
            for (i, slot) in changes {
                deck[i] = slot;
            }
            ids[out] = id;
            state = Projected::new(self.model, &ids, self.p);
            current = next;
            if state.base > best.0 {
                best = (state.base, deck.clone());
            }
        }
        *deck = best.1;
    }

    // Exact best 23 under additive card weights: grades in column `plan` plus
    // `lambda` by curve bin, meeting `need` (source, payoff) of that plan.
    fn solve(&self, plan: usize, need: (u8, u8), lambda: [f64; 6]) -> Option<Slots> {
        let model = self.model;
        let alpha = model.weights[10 + P] / 46.;
        let (s, q) = (usize::from(need.0) + 1, usize::from(need.1) + 1);
        let size = 24 * s * q;
        let at = |n: usize, x: usize, y: usize| (n * s + x) * q + y;
        let mut dp = vec![f64::NEG_INFINITY; size];
        dp[0] = 0.;
        // Per visit and state: chosen option (MAX for none) and previous state.
        let mut trace: Vec<Vec<(u16, u32)>> = Vec::with_capacity(self.options.len());
        for sets in &self.options {
            let mut next = dp.clone();
            let mut from: Vec<(u16, u32)> = (0..size as u32).map(|i| (u16::MAX, i)).collect();
            for n in 0..24 {
                for x in 0..s {
                    for y in 0..q {
                        let i = at(n, x, y);
                        if dp[i] == f64::NEG_INFINITY {
                            continue;
                        }
                        for (o, set) in sets.iter().enumerate() {
                            if n + set.len() > 23 {
                                continue;
                            }
                            let (mut w, mut x2, mut y2) = (dp[i], x, y);
                            for &id in set {
                                let c = &model.cards[id as usize];
                                w += alpha * f64::from(c.grade[plan][self.p])
                                    + lambda[curve::bin(id)];
                                if plan < P {
                                    x2 += usize::from(c.source >> plan & 1 == 1);
                                    y2 += usize::from(c.payoff >> plan & 1 == 1);
                                }
                            }
                            let j = at(n + set.len(), x2.min(s - 1), y2.min(q - 1));
                            if w > next[j] {
                                next[j] = w;
                                from[j] = (o as u16, i as u32);
                            }
                        }
                    }
                }
            }
            dp = next;
            trace.push(from);
        }
        let mut state = at(23, s - 1, q - 1);
        if dp[state] == f64::NEG_INFINITY {
            return None;
        }
        let mut deck = Vec::with_capacity(23);
        for t in (0..self.options.len()).rev() {
            let (o, prev) = trace[t][state];
            if o != u16::MAX {
                deck.extend(self.options[t][o as usize].iter().map(|&id| (t, id)));
            }
            state = prev as usize;
        }
        Some(deck)
    }

    // Re-solve with the curve penalty linearized around the last deck: each
    // bin's weight is the logit change of trading one card of the fullest bin
    // for it, averaged with the previous weights.
    fn generate(&self, plan: usize, need: (u8, u8)) -> Vec<Slots> {
        let model = self.model;
        let penalty = |c: Curve| match &model.weights[11 + P..] {
            [slope, cap] => -slope * (cap - c.mana()).max(0.),
            _ => 0.,
        };
        let mut lambda = [0.; 6];
        let mut decks: Vec<Slots> = Vec::new();
        for _ in 0..ROUNDS {
            let Some(deck) = self.solve(plan, need, lambda) else {
                break;
            };
            if decks.contains(&deck) {
                break;
            }
            let mut curve = Curve::default();
            for &(_, id) in &deck {
                curve.add(id);
            }
            decks.push(deck);
            let base = penalty(curve);
            let full = (0..6).max_by_key(|&b| curve.0[b]).unwrap();
            let mut next = [0.; 6];
            for (b, weight) in next.iter_mut().enumerate() {
                if b != full {
                    let mut c = curve;
                    c.0[b] += 1;
                    c.0[full] -= 1;
                    *weight = penalty(c) - base;
                }
            }
            lambda = std::array::from_fn(|b| 0.5 * (lambda[b] + next[b]));
        }
        decks
    }
}

struct Candidate {
    value: f64,
    p: usize,
    plan: usize,
    ids: Vec<CardId>,
    deck: Slots,
}

impl Candidate {
    fn new(space: &Space, deck: Slots, value: f64) -> Self {
        let mut ids: Vec<_> = deck.iter().map(|d| d.1).collect();
        ids.sort_unstable();
        let plan = space.score(&deck).1;
        Self {
            value,
            p: space.p,
            plan,
            ids,
            deck,
        }
    }
}

// Best first; ties by pair and spells so results are reproducible.
fn sort(all: &mut [Candidate]) {
    all.sort_by(|a, b| {
        b.value
            .total_cmp(&a.value)
            .then_with(|| (a.p, &a.ids).cmp(&(b.p, &b.ids)))
    });
}

// Climb from the DP decks of every main plan, plus no plan. One candidate per
// distinct list of spells.
fn explore(space: &Space) -> Vec<Candidate> {
    let mut modes = vec![(P, (0, 0))];
    for (k, plan) in space.model.plans.iter().enumerate() {
        // Federation counts distinct types; leave that to the climb.
        let source = if plan.name == "federation" {
            0
        } else {
            plan.source
        };
        modes.push((k, (source, plan.payoff)));
    }
    let mut found: Vec<Candidate> = Vec::new();
    for (plan, need) in modes {
        for mut deck in space.generate(plan, need) {
            let value = space.climb(&mut deck);
            let c = Candidate::new(space, deck, value);
            if found.iter().all(|f| f.ids != c.ids) {
                found.push(c);
            }
        }
    }
    found
}

// Anneal and climb RUNS times, each from the best deck so far.
fn refine(space: &Space, c: &mut Candidate, rng: &mut Sampler, moves: usize) {
    for run in 0..RUNS {
        let mut deck = c.deck.clone();
        let plan = if run % 2 == 0 { c.plan } else { P };
        space.anneal(&mut deck, rng, plan, moves);
        let value = space.climb(&mut deck);
        if value > c.value {
            *c = Candidate::new(space, deck, value);
        }
    }
}

// Refine candidates in parallel, each with its own random stream.
fn refine_all<'a>(
    spaces: &[Space],
    chosen: impl Iterator<Item = &'a mut Candidate>,
    key: u64,
    moves: usize,
) {
    std::thread::scope(|s| {
        for c in chosen {
            let space = &spaces[c.p];
            s.spawn(move || {
                let mut rng = Sampler(key ^ ((c.p as u64) << 8) ^ c.plan as u64);
                refine(space, c, &mut rng, moves);
            });
        }
    });
}

struct Best {
    result: ResultDeck,
    // Card taken at each of the 42 picks and whether the deck uses it.
    picks: Vec<(CardId, bool)>,
}

/// Best deck over all pairs that passes the same mana gate as `build`.
fn best(seed: u64) -> Option<Best> {
    let visits = visits(seed);
    let spaces: Vec<_> = (0..PAIRS.len()).map(|p| Space::new(&visits, p)).collect();
    let mut all: Vec<Candidate> = std::thread::scope(|s| {
        let jobs: Vec<_> = spaces
            .iter()
            .map(|space| s.spawn(|| explore(space)))
            .collect();
        jobs.into_iter().flat_map(|j| j.join().unwrap()).collect()
    });
    sort(&mut all);
    let top = all.first()?.value;
    let mut basins = Vec::new();
    let near = all.iter_mut().filter(|c| {
        let basin = (c.p, c.plan);
        let n = basins.iter().filter(|&&b| b == basin).count();
        basins.push(basin);
        c.value >= top - MARGIN && n < KEEP
    });
    refine_all(&spaces, near, seed ^ 0x6a09e667f3bcc909, MOVES);
    sort(&mut all);
    let key = seed ^ 0x6a09e667f3bcc909 ^ 0x5be0cd19137e2179;
    refine_all(&spaces, all.iter_mut().take(LEADERS), key, LONG);
    sort(&mut all);
    for c in all {
        let pair = PAIRS[c.p];
        let spells: [CardId; 23] = c.ids.clone().try_into().unwrap();
        let deck = Deck {
            pair,
            spells,
            stats: deck::evaluate_deck(&spells, pair),
        };
        let mana = tempo::mana_gate(&deck, 2000);
        if mana < 6.5 {
            continue;
        }
        let picks = replay(seed, &visits, &c.deck, c.p);
        return Some(Best {
            result: ResultDeck {
                deck,
                value: c.value,
                plan: c.plan,
                pair: c.p,
                mana,
            },
            picks,
        });
    }
    None
}

// Turn visit choices into 42 picks and replay them against the real bots.
// Picks the deck does not need take the highest-ranked card for the pair.
fn replay(seed: u64, visits: &[Visit], slots: &Slots, p: usize) -> Vec<(CardId, bool)> {
    let mut want: Vec<Option<CardId>> = vec![None; 42];
    for (t, visit) in visits.iter().enumerate() {
        let mine: Vec<_> = slots.iter().filter(|s| s.0 == t).map(|s| s.1).collect();
        match mine[..] {
            [a, b] => {
                let (first, wheel) = if visit.pairs.contains(&[a, b]) {
                    (a, b)
                } else {
                    (b, a)
                };
                want[visit.step] = Some(first);
                want[visit.step + 8] = Some(wheel);
            }
            [a] => want[visit.step] = Some(a),
            _ => {}
        }
    }
    let mut draft = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Rate);
    let mut picks = Vec::with_capacity(42);
    while let Some(pack) = draft.pack(0) {
        let planned = want[draft.step()];
        let index = match planned {
            Some(id) => pack.iter().position(|&c| c == id).expect("planned card"),
            None => (0..pack.len())
                .min_by_key(|&i| rank(pack[i], p, P))
                .unwrap(),
        };
        let id = bots.advance(&mut draft, Some(index))[0];
        picks.push((id, planned.is_some()));
    }
    picks
}

pub fn run(seed: u64) {
    println!("TRK best deck | seed={seed} | other seats: rate");
    let Some(best) = best(seed) else {
        println!("No two-color deck passed the curve gate");
        return;
    };
    for (step, (id, used)) in best.picks.iter().enumerate() {
        println!(
            "P{}P{} [{id:3}] {}{}",
            step / 14 + 1,
            step % 14 + 1,
            INFO[*id as usize].name,
            if *used { " *" } else { "" }
        );
    }
    let r = best.result;
    let plan = CURVE_MODEL.plans.get(r.plan).map_or("all", |k| k.name);
    println!(
        "{} {plan} estimate={:.5} mana={:.4}",
        CURVE_MODEL.pairs[r.pair], r.value, r.mana
    );
    r.deck.print();
}

pub fn table(start: u64, pods: u32) {
    println!("seed,value,pair,plan,mana,micros");
    for n in 0..pods {
        let seed = start.wrapping_add(u64::from(n));
        let time = std::time::Instant::now();
        let result = best(seed);
        let micros = time.elapsed().as_micros();
        match result {
            Some(Best { result: r, .. }) => println!(
                "{seed},{},{},{},{},{micros}",
                r.value,
                CURVE_MODEL.pairs[r.pair],
                CURVE_MODEL.plans.get(r.plan).map_or("all", |k| k.name),
                r.mana
            ),
            None => println!("{seed},-1,-,-,0,{micros}"),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn wheels_match_the_engine() {
        let visits = visits(7);
        assert_eq!(visits.len(), 24);
        for visit in visits.iter().filter(|t| t.step % 14 < 6) {
            for i in 0..visit.pack.len() {
                let mut draft = Draft::new(Sampler(7).pod());
                let mut bots = Bots::new(7, Policy::Rate);
                while draft.step() < visit.step + 8 {
                    let pack = draft.pack(0).unwrap();
                    let index = if draft.step() == visit.step {
                        pack.iter().position(|&c| c == visit.pack[i]).unwrap()
                    } else {
                        0
                    };
                    bots.advance(&mut draft, Some(index));
                }
                let mut seen = draft.pack(0).unwrap().to_vec();
                let mut expected = wheel(&visit.pack, i, visit.step % 14);
                seen.sort_unstable();
                expected.sort_unstable();
                assert_eq!(seen, expected);
            }
        }
    }

    #[test]
    fn best_deck_is_drafted() {
        let best = best(42).unwrap();
        let mut used: Vec<_> = best.picks.iter().filter(|p| p.1).map(|p| p.0).collect();
        used.sort_unstable();
        assert_eq!(used, best.result.deck.spells);
        let r = &best.result;
        assert_eq!(r.value, score(&CURVE_MODEL, &r.deck.spells, r.pair).0);
    }
}
