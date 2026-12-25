//! Exact single replacements of a full projected 23, without rescanning the deck.
use super::*;

pub(super) struct Projected {
    model: &'static Model,
    curve: Curve,
    pair: usize,
    ids: [CardId; 23],
    source: [u8; P],
    payoff: [u8; P],
    types: u128,
    repeated: u128,
    grades: [u32; P + 1],
    pub(super) base: f64,
}

impl Projected {
    pub(super) fn new(model: &'static Model, list: &[CardId], pair: usize) -> Self {
        let ids: [CardId; 23] = list[..23].try_into().unwrap();
        let mut state = Self {
            model,
            curve: Curve::default(),
            pair,
            ids,
            source: [0; P],
            payoff: [0; P],
            types: 0,
            repeated: 0,
            grades: [0; P + 1],
            base: score(model, &ids, pair).0,
        };
        for id in ids {
            state.curve.add(id);
            let c = &model.cards[id as usize];
            state.repeated |= state.types & c.types;
            state.types |= c.types;
            for k in 0..P {
                state.source[k] += ((c.source >> k) & 1) as u8;
                state.payoff[k] += ((c.payoff >> k) & 1) as u8;
            }
            for (sum, grades) in state.grades.iter_mut().zip(&c.grade) {
                *sum += u32::from(grades[pair]);
            }
        }
        state
    }

    pub(super) fn replace(&self, old: CardId, id: CardId) -> f64 {
        self.replace_as(old, id, None)
    }

    /// Like `replace`. With `Some((plan, gap))` it grades the deck as if
    /// `plan` were the main plan and subtracts `gap` per source or payoff card
    /// still missing for that plan.
    pub(super) fn replace_as(&self, old: CardId, id: CardId, forced: Option<(usize, f64)>) -> f64 {
        let model = self.model;
        let a = &model.cards[old as usize];
        let b = &model.cards[id as usize];
        // Types shared by multiple cards survive removing any single copy.
        let types = (self.types & !a.types) | self.repeated | b.types;
        let adjust = |counts: [u8; P], out: u16, input: u16| -> [u8; P] {
            std::array::from_fn(|i| counts[i] - ((out >> i) & 1) as u8 + ((input >> i) & 1) as u8)
        };
        let source = adjust(self.source, a.source, b.source);
        let payoff = adjust(self.payoff, a.payoff, b.payoff);
        let (logit, main) = strategy(model, self.pair, source, payoff, types);
        let (plan, penalty) = match forced {
            None => (main, 0.),
            Some((plan, gap)) => {
                let k = &model.plans[plan];
                let have = if k.name == "federation" {
                    types.count_ones() as u8
                } else {
                    source[plan]
                };
                let missing = k.source.saturating_sub(have) + k.payoff.saturating_sub(payoff[plan]);
                (plan, gap * f64::from(missing))
            }
        };
        let sum = self.grades[plan] - u32::from(a.grade[plan][self.pair])
            + u32::from(b.grade[plan][self.pair]);
        probability(model, logit, sum, self.curve.replace(old, id)) - penalty
    }

    pub(super) fn upgrade(&self, id: CardId) -> (f64, Option<usize>) {
        let mut best = (self.base, None);
        for (i, &old) in self.ids.iter().enumerate() {
            if old == id || (i > 0 && old == self.ids[i - 1]) {
                continue;
            }
            let value = self.replace(old, id);
            if value > best.0 {
                best = (value, Some(i));
            }
        }
        best
    }

    // One shared local optimum for the whole observed pack. The pack itself
    // never enters the sideboard or any other candidate's evaluation.
    pub(super) fn prepare(
        model: &'static Model,
        list: &mut [CardId],
        pair: usize,
        local: bool,
    ) -> Self {
        loop {
            let state = Self::new(model, list, pair);
            if !local {
                return state;
            }
            let mut best = state.base;
            let mut change = None;
            for j in 23..list.len() {
                if j > 23 && list[j] == list[j - 1] {
                    continue;
                }
                let (value, index) = state.upgrade(list[j]);
                if let Some(i) = index
                    && value > best
                {
                    best = value;
                    change = Some((i, j));
                }
            }
            let Some((i, j)) = change else {
                return state;
            };
            list.swap(i, j);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn incremental_replacements_match_full_scoring() {
        for model in [&*MODEL, &*CURVE_MODEL] {
            let mut rng = Sampler(45261);
            let mut switched = false;
            for (p, &pair) in PAIRS.iter().enumerate() {
                let eligible: Vec<_> = (0..INFO.len() as CardId)
                    .filter(|&id| deck::eligible(id, pair))
                    .collect();
                for _ in 0..12 {
                    let mut ids: [CardId; 23] =
                        std::array::from_fn(|_| eligible[rng.index(eligible.len())]);
                    ids[1] = ids[0];
                    let state = Projected::new(model, &ids, p);
                    let start = score(model, &ids, p);
                    for &id in eligible.iter().step_by(9) {
                        let mut best = start.0;
                        for i in 0..23 {
                            let mut trial = ids;
                            trial[i] = id;
                            let expected = score(model, &trial, p);
                            switched |= start.1 != expected.1;
                            assert_eq!(expected.0, state.replace(ids[i], id));
                            best = best.max(expected.0);
                        }
                        assert_eq!(best, state.upgrade(id).0);
                    }
                }
            }
            assert!(switched);
        }
    }

    #[test]
    fn local_search_preserves_inventory_and_stops_at_one_swap_optimum() {
        for (p, &pair) in PAIRS.iter().enumerate() {
            let mut pool: Vec<_> = (0..INFO.len() as CardId)
                .filter(|&id| deck::eligible(id, pair))
                .take(38)
                .collect();
            let inventory = pool.clone();
            let old = score(&MODEL, &pool[..23], p).0;
            let state = Projected::prepare(&MODEL, &mut pool, p, true);
            assert!(state.base >= old);
            for &id in &pool[23..] {
                assert_eq!(state.upgrade(id), (state.base, None));
            }
            pool.sort_unstable();
            assert_eq!(pool, inventory);
        }
    }
}
