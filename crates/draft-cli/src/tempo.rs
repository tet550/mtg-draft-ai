//! Four-turn mana and printed-power estimates, without opponent or future draws.
use crate::{
    bot::CARDS,
    deck::{BASICS, INFO},
    trk::Sampler,
};
use std::io::{self, BufRead};

#[derive(Clone, Copy, Default)]
struct Card {
    id: u16,
    land: Option<usize>,
    mana: u8,
    need: [u8; 2],
    power: u8,
    legend: u16,
}

fn compile(ids: &[usize; 40]) -> Result<[Card; 40], String> {
    let mut colors = Vec::new();
    for &id in ids {
        let f = INFO.get(id).ok_or("Invalid TRK card ID")?;
        if f.land {
            let color = BASICS
                .iter()
                .position(|&s| s == f.name)
                .ok_or("Only basic lands supported")?;
            if !colors.contains(&color) {
                colors.push(color);
            }
        }
    }
    if !(1..=2).contains(&colors.len()) {
        return Err("Expected one or two basic land types".into());
    }
    colors.sort_unstable();
    let mask = colors.iter().fold(0u8, |m, c| m | (1 << c));
    let mut result = [Card::default(); 40];
    let mut legends = Vec::new();
    for (target, &id) in result.iter_mut().zip(ids) {
        let f = &INFO[id];
        let c = &CARDS[id];
        if f.land {
            target.land = colors.iter().position(|&i| BASICS[i] == f.name);
            continue;
        }
        if f.variable
            || !(1..=4).contains(&f.mv)
            || (c.mask & !mask != 0 && !(c.hybrid && c.mask & mask != 0))
        {
            continue;
        }
        target.id = id as u16;
        target.mana = f.mv as u8;
        target.power = f.power;
        for (i, &color) in colors.iter().enumerate() {
            target.need[i] = if c.hybrid && c.mask & !mask != 0 {
                if c.mask & (1 << color) != 0 { 2 } else { 0 }
            } else {
                f.pips[color] as u8
            };
        }
        if f.legendary && ids.iter().filter(|&&x| x == id).count() > 1 {
            let index = legends.iter().position(|&x| x == id).unwrap_or_else(|| {
                legends.push(id);
                legends.len() - 1
            });
            target.legend = 1u16
                .checked_shl(index as u32)
                .ok_or("Too many distinct duplicate legends")?;
        }
    }
    Ok(result)
}

#[derive(Default, Clone, Copy)]
struct Action {
    used: u16,
    legends: u16,
    spent: u8,
    power: u8,
    need: [u8; 2],
}
impl Action {
    fn score(self) -> (u8, u8, u32) {
        (self.spent, self.power, self.used.count_ones())
    }
}

// For two colors, total cost plus minimum colored pips fully determines feasibility.
fn search(hand: &[Card], mut options: u16, lands: [u8; 2], a: Action, best: &mut Action) {
    if a.score() > best.score() {
        *best = a;
    }
    if a.spent == lands[0] + lands[1] {
        return;
    }
    while options != 0 {
        let i = options.trailing_zeros() as usize;
        options &= options - 1;
        let c = hand[i];
        let spent = a.spent + c.mana;
        if spent > lands[0] + lands[1] || a.legends & c.legend != 0 {
            continue;
        }
        let need = [a.need[0] + c.need[0], a.need[1] + c.need[1]];
        if need[0] > lands[0] || need[1] > lands[1] {
            continue;
        }
        search(
            hand,
            options,
            lands,
            Action {
                used: a.used | (1 << i),
                legends: a.legends | c.legend,
                spent,
                power: a.power + c.power,
                need,
            },
            best,
        );
    }
}

pub(crate) fn mana_gate(deck: &crate::deck::Deck, trials: u32) -> f64 {
    let mut ids = [0; 40];
    for (slot, &id) in ids.iter_mut().zip(&deck.spells) {
        *slot = id as usize;
    }
    let mut pos = 23;
    for (color, n) in deck.pair.into_iter().zip(deck.stats.lands()) {
        let id = INFO.iter().position(|f| f.name == BASICS[color]).unwrap();
        ids[pos..pos + n as usize].fill(id);
        pos += n as usize;
    }
    ids.sort_unstable();
    let result = simulate(&compile(&ids).unwrap(), 42, trials, false);
    (result[0] + result[6]) / 2.
}

#[cfg(test)]
fn play(cards: &[Card; 11], draw: usize) -> [u64; 6] {
    develop(cards, draw, None)
}

fn develop(
    cards: &[Card; 11],
    draw: usize,
    mut board: Option<&mut crate::combat::Board>,
) -> [u64; 6] {
    let mut lands = [0u8; 2];
    let mut held = [0u8; 2];
    let mut options = 0u16;
    let mut legends = 0;
    let mut seen = 0;
    let mut spent = 0;
    let mut power = 0;
    let mut double = false;
    let mut t3 = 0;
    let mut early = false;
    for turn in 1..=4 {
        while seen < 6 + turn + draw {
            let c = cards[seen];
            if let Some(i) = c.land {
                held[i] += 1;
            } else if c.mana > 0 {
                options |= 1 << seen;
            }
            seen += 1;
        }
        let mut best = Action::default();
        let mut chosen = None;
        for i in 0..2 {
            if held[i] == 0 {
                continue;
            }
            let mut sources = lands;
            sources[i] += 1;
            let mut action = Action::default();
            search(
                cards,
                options,
                sources,
                Action {
                    legends,
                    ..Action::default()
                },
                &mut action,
            );
            if chosen.is_none()
                || action.score() > best.score()
                || (action.score() == best.score() && lands[i] < lands[chosen.unwrap()])
            {
                chosen = Some(i);
                best = action;
            }
        }
        if let Some(i) = chosen {
            held[i] -= 1;
            lands[i] += 1;
        } else {
            search(
                cards,
                options,
                lands,
                Action {
                    legends,
                    ..Action::default()
                },
                &mut best,
            );
        }
        if let Some(state) = board.as_deref_mut() {
            let mut used = best.used;
            while used != 0 {
                state.add(cards[used.trailing_zeros() as usize].id);
                used &= used - 1;
            }
            state.colors = lands.iter().filter(|&&n| n > 0).count() as u8;
        }
        legends |= best.legends;
        options &= !best.used;
        spent += best.spent;
        power += best.power;
        double |= best.used.count_ones() >= 2;
        if turn == 2 {
            early = power > 0;
        }
        if turn == 3 {
            t3 = power;
        }
    }
    [
        spent as u64,
        double as u64,
        t3 as u64,
        power as u64,
        (power >= 8) as u64,
        early as u64,
    ]
}

fn simulate(cards: &[Card; 40], seed: u64, trials: u32, combat: bool) -> Vec<f64> {
    use crate::combat::{Board, WIDTH};
    let mut cache = std::collections::HashMap::new();
    let width = if combat { 6 + WIDTH } else { 6 };
    let mut rng = Sampler(seed);
    let mut sums = vec![0u64; 2 * width];
    for _ in 0..trials {
        let mut order: [usize; 40] = std::array::from_fn(|i| i);
        let sample = std::array::from_fn(|i| {
            order.swap(i, i + rng.index(40 - i));
            cards[order[i]]
        });
        for draw in 0..=1 {
            let mut board = Board::default();
            let base = develop(&sample, draw, combat.then_some(&mut board));
            let row = &mut sums[width * draw..width * (draw + 1)];
            if combat {
                board.canonicalize();
                let metrics = cache.entry(board).or_insert_with(|| board.evaluate());
                for (sum, &x) in row[6..].iter_mut().zip(metrics.iter()) {
                    *sum += u64::from(x);
                }
            }
            for (sum, x) in row.iter_mut().zip(base) {
                *sum += x;
            }
        }
    }
    sums.into_iter()
        .map(|sum| sum as f64 / trials as f64)
        .collect()
}

pub fn run(seed: u64, trials: u32, combat: bool) -> Result<(), String> {
    for line in io::stdin().lock().lines() {
        let ids: [usize; 40] = line
            .map_err(|e| e.to_string())?
            .split_whitespace()
            .map(str::parse)
            .collect::<Result<Vec<_>, _>>()
            .map_err(|_| "Invalid ID")?
            .try_into()
            .map_err(|_| "Expected 40 IDs per deck")?;
        println!("{:?}", simulate(&compile(&ids)?, seed, trials, combat));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    fn sample(names: &[&str]) -> [Card; 11] {
        let mut ids = [INFO
            .iter()
            .position(|c| c.name == "Humpback Whales")
            .unwrap(); 40];
        for (id, n) in ids.iter_mut().zip(names) {
            *id = INFO.iter().position(|c| c.name == *n).unwrap();
        }
        compile(&ids).unwrap()[..11].try_into().unwrap()
    }

    #[test]
    fn multi_spell_and_token() {
        let cards = sample(&[
            "Mountain",
            "Mountain",
            "Mountain",
            "Mountain",
            "Boarding Action",
            "Boarding Action",
            "Boarding Action",
            "Boarding Action",
        ]);
        assert_eq!(play(&cards, 0), [8, 1, 4, 8, 1, 1]);
    }

    #[test]
    fn colors_and_duplicate_legends() {
        let one = sample(&["Island", "Mountain", "Worf, Honor-Bound Warrior"]);
        assert_eq!(play(&one, 0), [0; 6]);
        let two = sample(&[
            "Mountain",
            "Mountain",
            "Worf, Honor-Bound Warrior",
            "Worf, Honor-Bound Warrior",
        ]);
        assert_eq!(play(&two, 0), [2, 0, 1, 1, 0, 1]);
    }

    #[test]
    fn no_draw_ahead() {
        let mut hand = sample(&[
            "Mountain",
            "Mountain",
            "Mountain",
            "Mountain",
            "Humpback Whales",
            "Humpback Whales",
            "Humpback Whales",
            "Humpback Whales",
            "Humpback Whales",
            "Humpback Whales",
            "Boarding Action",
        ]);
        assert_eq!(play(&hand, 0), [0; 6]);
        assert_eq!(play(&hand, 1), [2, 0, 0, 2, 0, 0]);
        hand.swap(10, 7);
        assert_eq!(play(&hand, 0), [2, 0, 2, 2, 0, 1]);
    }

    #[test]
    fn threshold_and_land_choice() {
        let cards = sample(&[
            "Island",
            "Mountain",
            "Mountain",
            "Island",
            "Starfleet Spanner Jockey",
            "Cantankerous Captain",
            "Starfleet Spanner Jockey",
            "Starfleet Spanner Jockey",
        ]);
        assert_eq!(play(&cards, 0), [9, 1, 5, 11, 1, 1]);
    }
}
