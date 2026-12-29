//! 取ったカードで組めるデッキの推定勝率の、速い見積もり。
//!
//! 推定勝率の式とデッキの条件は pool_deck と同じで、探し方だけを簡単にしたもの。値の高い2つの色の組と、それに1色を
//! タッチしたデッキだけを、カードごとの値の高い順に組んでから、1枚ずつの入れ替えと、基本土地以外の土地の追加で上げる。

use super::{Counts, LANDS, Mode, NONE, PENALTY, TOUCH};
use crate::data::{Card, data};
use crate::winrate::{COLORS, NAMED, THEMES};
use std::sync::OnceLock;

/// 主な色: 単色5つと2色10組。
pub const COMBOS: [&str; 15] = [
    "W", "U", "B", "R", "G", "WU", "WB", "WR", "WG", "UB", "UR", "UG", "BR", "BG", "RG",
];
/// 特徴の数の上限: 点数など6、デッキの色3、テーマ10、基本土地の配分39（Mode の特徴と、色マナがそろわない見込み）。
const WIDTH: usize = 58;
/// 色源の数の上限（土地の枚数）+ 1。
const SOURCES: usize = 18;
const PAIRS: usize = 2; // 調べる色の組の数
const BEHIND: f64 = 2.0; // おおまかな推定勝率が最高からこれより低いデッキは、ほかで条件に合えば調べない
const SWAPS: usize = 12; // 入れ替えの回数の上限
const MARGIN: f64 = 0.25; // 見積もりがこれより下がる入れ替えは確かめない
const OFF: f64 = 2.0; // 条件から外れた1枚ごとに、推定勝率から引く値
const OUT: f64 = 5.0; // 条件から外れた枚数は、ここまで数える
const MISSING: f64 = 1.5; // 足りないカード1枚ごとに、さらに引く値

/// 主な色、タッチの色、土地の枚数を決めたときの、見積もりに使う表。添字は Mode の番号。
struct Plan {
    mode: Mode,
    /// 特徴と、基本土地だけのときの配分ごとの色マナがそろわない見込み。
    rows: Vec<[f64; WIDTH]>,
    /// デッキに1枚入れたときの値の見積もり（テーマと構成の範囲は見ない）。
    value: Vec<f64>,
    /// 色マナの記号が1種類のカードの、色源の数ごとの、色マナがそろわない見込み。
    stuck: Vec<[f64; SOURCES]>,
}

/// 主な色とタッチの色を決めたときの、土地の枚数（LANDS）ごとの表。
type Role = [Plan; LANDS.len()];

/// 主な色の組（COMBOS）ごとの、タッチなし（初め）と、ほかの1色をタッチするときの表。
fn plans() -> &'static Vec<Vec<Role>> {
    static PLANS: OnceLock<Vec<Vec<Role>>> = OnceLock::new();
    PLANS.get_or_init(|| {
        let all: Vec<Card> = (0..data().cards.len() as Card).collect();
        let role = |colors: &str, touch: &str| -> Role {
            LANDS.map(|lands| Plan::new(Mode::new(&all, colors, touch, lands).unwrap()))
        };
        let roles = |colors: &str| {
            let others = COLORS.chars().filter(|&c| !colors.contains(c));
            let touches = std::iter::once(String::new()).chain(others.map(String::from));
            touches.map(|touch| role(colors, &touch)).collect()
        };
        COMBOS.iter().map(|colors| roles(colors)).collect()
    })
}

/// 土地の枚数の少ないほうの、おおまかな推定勝率の高い順に並べる。
fn sorted<'a, T>(pool: &[Card], items: impl Iterator<Item = (&'a Role, T)>) -> Vec<(f64, T)> {
    let mut out: Vec<(f64, T)> = items
        .map(|(role, item)| (role[0].rough(pool), item))
        .collect();
    out.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
    out
}

/// 取ったカード pool で組める最高デッキの推定勝率の見積もり。
///
/// 条件から外れるか、カードが足りないときは、その枚数に応じて OFF と MISSING の分を引く。
pub fn estimate(pool: &[Card]) -> f64 {
    let pairs = sorted(pool, plans().iter().map(|roles| (&roles[0], roles)));
    let roles = pairs[..PAIRS].iter().flat_map(|(_, roles)| *roles);
    let roles = sorted(pool, roles.map(|role| (role, role)));
    let (mut win, mut off) = (f64::NEG_INFINITY, f64::INFINITY);
    for (rough, role) in &roles {
        if off == 0.0 && *rough < roles[0].0 - BEHIND {
            break;
        }
        for plan in *role {
            let (w, o) = plan.build(pool);
            if w - PENALTY * o > win - PENALTY * off {
                (win, off) = (w, o);
            }
        }
    }
    win - OFF * off.min(OUT)
}

fn add(total: &mut [f64; WIDTH], row: &[f64; WIDTH], sign: f64) {
    for (x, y) in total.iter_mut().zip(row) {
        *x += sign * y;
    }
}

impl Plan {
    fn new(mode: Mode) -> Plan {
        let d = data();
        let counts = mode.counts(&[]);
        let slots = 0..mode.needs.len();
        let rows = slots
            .clone()
            .map(|slot| {
                let mut row = [0.0; WIDTH];
                row[..mode.stk].copy_from_slice(mode.fixed_row(slot));
                for j in 0..counts.splits {
                    row[mode.stk + j] = mode.stuck(slot, &counts, j);
                }
                row
            })
            .collect();
        let value = slots
            .clone()
            .map(|slot| mode.worth(slot, &counts))
            .collect();
        let stuck = slots
            .map(|slot| {
                let mut row = [0.0; SOURCES];
                if let [(_, n)] = mode.needs[slot][..] {
                    for (sources, x) in row.iter_mut().enumerate() {
                        *x = d.short40(sources, mode.draws[slot], n);
                    }
                }
                row
            })
            .collect();
        Plan {
            mode,
            rows,
            value,
            stuck,
        }
    }

    /// 唱えられるカードの（値, 番号）。タッチの色のカードは、値の高い TOUCH 枚まで。
    fn spells(&self, pool: &[Card]) -> Vec<(f64, usize)> {
        let slots = pool.iter().map(|&c| self.mode.slots[c as usize]);
        let slots = slots.filter(|&slot| slot != NONE && !self.mode.land[slot as usize]);
        let mut spells = Vec::with_capacity(pool.len());
        spells.extend(slots.map(|slot| (self.value[slot as usize], slot as usize)));
        if self.mode.used.len() > self.mode.colors.len() {
            let touch = 6 + self.mode.colors.len(); // タッチの色が要るかの列
            let mut count = 0;
            spells.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
            spells.retain(|&(_, slot)| {
                let touch = self.rows[slot][touch] > 0.0;
                count += touch as usize;
                !touch || count <= TOUCH
            });
        }
        spells
    }

    /// 値の高い順に size 枚を入れたデッキの、おおまかな推定勝率。
    fn rough(&self, pool: &[Card]) -> f64 {
        let mut spells = self.spells(pool);
        let size = self.mode.size;
        if spells.len() > size {
            spells.select_nth_unstable_by(size - 1, |a, b| b.0.total_cmp(&a.0));
            spells.truncate(size);
        }
        let missing = (size - spells.len()) as f64;
        self.mode.base + spells.iter().map(|s| s.0).sum::<f64>() - 2.0 * MISSING * missing
    }

    /// 取ったカードで組んだデッキの（推定勝率, 条件から外れた枚数）。
    fn build(&self, pool: &[Card]) -> (f64, f64) {
        let size = self.mode.size;
        let mut spells = self.spells(pool);
        spells.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
        let mut total = [0.0; WIDTH];
        for &(_, slot) in spells.iter().take(size) {
            add(&mut total, &self.rows[slot], 1.0);
        }
        let score = |total: &[f64; WIDTH]| {
            let (win, off, _) = self.mode.score(total, 0, 0);
            (win, off)
        };
        let (mut win, mut off) = score(&total);
        if spells.len() < size {
            let missing = (size - spells.len()) as f64;
            return (win - MISSING * missing, off + missing);
        }
        for _ in 0..SWAPS {
            // 構成の範囲に入っていれば、値とテーマの変化から見積もって、上がりそうな入れ替えだけを確かめる。
            let guess: Vec<f64> = if off == 0.0 {
                let effect = self.theme_effect(&total);
                spells
                    .iter()
                    .map(|&(value, slot)| value + effect(&self.rows[slot]))
                    .collect()
            } else {
                vec![0.0; spells.len()]
            };
            let mut best = (win - PENALTY * off + 1e-6, None);
            for b in size..spells.len() {
                let mut more = total;
                add(&mut more, &self.rows[spells[b].1], 1.0);
                for a in 0..size {
                    if guess[b] < guess[a] - MARGIN || spells[a].1 == spells[b].1 {
                        continue;
                    }
                    let mut swapped = more;
                    add(&mut swapped, &self.rows[spells[a].1], -1.0);
                    let (w, o) = score(&swapped);
                    if w - PENALTY * o > best.0 {
                        best = (w - PENALTY * o, Some((a, b, swapped, w, o)));
                    }
                }
            }
            let Some((a, b, swapped, w, o)) = best.1 else {
                break;
            };
            spells.swap(a, b);
            (total, win, off) = (swapped, w, o);
        }
        self.add_lands(pool, &spells[..size], total, win, off)
    }

    /// 今のデッキに1枚加えたときの、テーマの点数の変化を見積もる関数。
    fn theme_effect(&self, total: &[f64; WIDTH]) -> impl Fn(&[f64; WIDTH]) -> f64 {
        let (pay, mem) = (self.mode.pay, self.mode.mem);
        let themes = &data().model.themes;
        let effect: [(f64, f64); THEMES.len()] = std::array::from_fn(|t| {
            if t == NAMED {
                // 素材は土地の名前の種類。基本土地2種類とみなす。
                (themes[t].points * (2.0 - themes[t].mean), 0.0)
            } else {
                let members = total[mem + t] - themes[t].mean;
                (
                    themes[t].points * members,
                    themes[t].points * total[pay + t],
                )
            }
        });
        move |row| {
            let parts = effect.iter().enumerate();
            parts
                .map(|(t, (p, m))| p * row[pay + t] + m * row[mem + t])
                .sum()
        }
    }

    /// 基本土地以外の土地を、推定勝率が上がるだけ1枚ずつ基本土地と入れ替える。
    fn add_lands(
        &self,
        pool: &[Card],
        spells: &[(f64, usize)],
        mut total: [f64; WIDTH],
        mut win: f64,
        mut off: f64,
    ) -> (f64, f64) {
        let mode = &self.mode;
        let mut rest: Vec<Card> = pool
            .iter()
            .copied()
            .filter(|&c| mode.usable(c) && mode.is_land(c))
            .collect();
        if rest.is_empty() {
            return (win, off);
        }
        rest.sort_unstable();
        // 色マナの記号が1種類のカードは、記号ごとに、色源の数ごとの見込みの和にまとめておく。
        let mut by_key = vec![[0.0; SOURCES]; mode.keys.len()];
        let mut others = Vec::new();
        for &(_, slot) in spells {
            match mode.needs[slot][..] {
                [] => {}
                [(k, _)] => by_key[k]
                    .iter_mut()
                    .zip(&self.stuck[slot])
                    .for_each(|(x, y)| *x += y),
                _ => others.push(slot),
            }
        }
        let stuck = |counts: &Counts, j: usize| -> f64 {
            let one = by_key
                .iter()
                .enumerate()
                .map(|(k, row)| row[counts.count[k * counts.splits + j]]);
            one.sum::<f64>()
                + others
                    .iter()
                    .map(|&slot| mode.stuck(slot, counts, j))
                    .sum::<f64>()
        };
        let mut lands: Vec<Card> = Vec::new();
        while lands.len() < mode.lands {
            let mut best = (win - PENALTY * off + 1e-6, None);
            for (i, &c) in rest.iter().enumerate() {
                if i > 0 && rest[i - 1] == c {
                    continue;
                }
                lands.push(c);
                let counts = mode.counts(&lands);
                let mut more = total;
                add(&mut more, &self.rows[mode.slot(c)], 1.0);
                for j in 0..counts.splits {
                    more[mode.stk + j] = stuck(&counts, j);
                }
                let (w, o, _) = mode.score(&more, super::distinct(&lands), lands.len());
                if w - PENALTY * o > best.0 {
                    best = (w - PENALTY * o, Some((i, more, w, o)));
                }
                lands.pop();
            }
            let Some((i, more, w, o)) = best.1 else {
                break;
            };
            lands.push(rest.remove(i));
            (total, win, off) = (more, w, o);
        }
        (win, off)
    }
}
