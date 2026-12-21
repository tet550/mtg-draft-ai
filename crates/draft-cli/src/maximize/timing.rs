//! Compare commitment policies on the same openings and pick prefixes.
use super::*;
const M: Scoring = Scoring::Calibrated;

fn predict(pool: &[CardId], samples: &[Future]) -> usize {
    let values: [f64; 10] = std::array::from_fn(|p| {
        let pair = PAIRS[p];
        samples
            .iter()
            .map(|sample| {
                let mut list: Vec<_> = pool
                    .iter()
                    .copied()
                    .filter(|&id| deck::eligible(id, pair))
                    .chain(sample[p][pool.len()..].iter().flatten().copied())
                    .collect();
                list.sort_unstable_by_key(|&id| rank(M, id, p, P));
                list.truncate(23);
                score(M, &list, p).0
            })
            .sum::<f64>()
    });
    (0..10)
        .max_by(|&i, &j| values[i].total_cmp(&values[j]))
        .unwrap()
}

fn replay(
    seed: u64,
    prefix: &[CardId],
    p: usize,
    samples: &[Future],
    dynamic: bool,
) -> [CardId; 42] {
    let mut table = Draft::new(Sampler(seed).pod());
    let mut bots = Bots::new(seed, Policy::Color);
    let mut pool = [0; 42];
    for t in 0..42 {
        let pack = table.pack(0).unwrap();
        let choice = if t < prefix.len() {
            Some(
                pack.iter()
                    .position(|&id| id == prefix[t])
                    .expect("original prefix"),
            )
        } else {
            let values = dynamic.then(|| project_for(M, pack, &pool[..t], samples, Some(p)).values);
            (0..pack.len())
                .filter(|&i| deck::eligible(pack[i], PAIRS[p]))
                .min_by(|&i, &j| {
                    let key = |k: usize| rank(M, pack[k], p, P);
                    values
                        .as_ref()
                        .map_or(std::cmp::Ordering::Equal, |v| v[j].total_cmp(&v[i]))
                        .then_with(|| key(i).cmp(&key(j)))
                })
        };
        pool[t] = bots.advance(&mut table, choice)[0];
    }
    pool
}

fn report(
    seed: u64,
    t: usize,
    policy: &str,
    p: usize,
    pool: &[CardId; 42],
    result: Option<&ResultDeck>,
) {
    let mut spells = result.map_or_else(Vec::new, |d| d.deck.spells.to_vec());
    let used = pool.map(|id| {
        if let Some(i) = spells.iter().position(|&x| x == id) {
            spells.swap_remove(i);
            '1'
        } else {
            '0'
        }
    });
    let eligible = pool.map(|id| {
        if deck::eligible(id, PAIRS[p]) {
            '1'
        } else {
            '0'
        }
    });
    println!(
        "{seed},{t},{policy},{},{},{},{}",
        MODEL.pairs[p],
        result.map_or(-1., |d| d.value),
        used.iter().collect::<String>(),
        eligible.iter().collect::<String>()
    );
}

pub fn run(start: u64, pods: u32, count: usize) {
    println!("seed,prefix,policy,pair,value,used,eligible");
    for offset in 0..pods {
        let seed = start.wrapping_add(offset as u64);
        let samples = continuations(M, seed, count);
        let pool = draft(M, seed, &samples, false);
        let Some(base) = build(M, &pool) else {
            println!("{seed},42,base,-,-1,,");
            continue;
        };
        report(seed, 42, "base", base.pair, &pool, Some(&base));
        let mut table = Draft::new(Sampler(seed).pod());
        let mut bots = Bots::new(seed, Policy::Color);
        let mut seen = 0;
        for t in [0, 4, 9, 14, 21, 28, 35] {
            while seen < t {
                let idx = table
                    .pack(0)
                    .unwrap()
                    .iter()
                    .position(|&id| id == pool[seen])
                    .unwrap();
                bots.advance(&mut table, Some(idx));
                seen += 1;
            }
            let prefix = &pool[..t];
            let pack = table.pack(0).unwrap();
            let visible: [f64; 10] = std::array::from_fn(|p| {
                let values = project_for(M, pack, prefix, &samples, Some(p)).values;
                values[best_index(pack, &values)]
            });
            let current = (0..10)
                .max_by(|&i, &j| visible[i].total_cmp(&visible[j]))
                .unwrap();
            let predicted = predict(prefix, &samples);
            for (policy, p, dynamic) in [
                ("known", base.pair, false),
                ("dynamic", base.pair, true),
                ("predicted", predicted, false),
                ("predicted_dynamic", predicted, true),
                ("visible_dynamic", current, true),
            ] {
                let picks = replay(seed, prefix, p, &samples, dynamic);
                let result = build_for(M, &picks, Some(p));
                report(seed, t, policy, p, &picks, result.as_ref());
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn replay_preserves_prefix_and_rebuilds_original() {
        let samples = continuations(M, 0, 8);
        let pool = draft(M, 0, &samples, false);
        let base = build(M, &pool).unwrap();
        assert_eq!(pool, replay(0, &pool, base.pair, &samples, false));
        assert_eq!(
            build_for(M, &pool, Some(base.pair)).unwrap().value,
            base.value
        );
        for dynamic in [true, false] {
            let result = replay(0, &pool[..14], base.pair, &samples, dynamic);
            assert_eq!(result[..14], pool[..14]);
            assert_eq!(
                build_for(M, &result, Some(base.pair)).unwrap().pair,
                base.pair
            );
        }
    }
}
