//! 最高デッキの探索（best_deck.py の Mode・Search・search）。
//!
//! 推定勝率は deck_winrate と同じ式を、カードごとの特徴の和から計算する。浮動小数点の計算は Python と同じ順に行う:
//! 特徴の和は列ごとに py_sum（Mode::total）、1枚ずつの増減は単純な足し算と引き算。

pub mod estimate;

use crate::data::{Card, DECK, data};
use crate::draft::Visit;
use crate::pyrandom::PyRandom;
use crate::winrate::{COLORS, Key, NAMED, THEMES, color_bit, py_sum};
use std::cmp::Ordering;
use std::collections::HashMap;
use std::hash::{BuildHasherDefault, Hasher};

/// デッキの色の数の上限。主な色（その色のマナが要るカードが4枚以上ある色）と、タッチの色を合わせて数える。
const COLORED: u32 = 3;
/// タッチの色のマナが要るカードの枚数の上限。
const TOUCH: usize = 3;
/// 土地の枚数。
pub const LANDS: [usize; 2] = [16, 17];
// 構成の範囲（docs/deck_winrate.md の、実際の40枚デッキの9割）。土地以外のカードで数える。
pub(crate) const CREATURES: (f64, f64) = (11.0, 18.0);
pub(crate) const CHEAP: (f64, f64) = (6.0, 14.0); // マナ総量2以下
pub(crate) const HEAVY: (f64, f64) = (1.0, 7.0); // マナ総量5以上
pub(crate) const AVERAGE: (f64, f64) = (2.5, 3.7); // マナ総量の平均
/// 色マナがそろう見込みがこれより低いカードは入れない。
pub(crate) const CASTABLE: f64 = 0.5;
/// テーマの見返りの枚数と、見返りを入れたときの素材の数の上限（winrate::THEMES の順）。
pub(crate) const THEME_LIMITS: [(f64, f64); 5] = [
    (4.0, 15.0),
    (3.0, 14.0),
    (1.0, 10.0),
    (2.0, 10.0),
    (4.0, 11.0),
];
// 探索の設定
pub(crate) const PENALTY: f64 = 100.0; // 条件から1枚外れるごとに推定勝率から引く値
const NEAR: f64 = 5.0; // 初期デッキの見積もりが最高からこの範囲の組だけを探す
const MARGIN: f64 = 1.0; // 見積もりがこれより下がる変更は確かめない
const TOP: usize = 3; // 呪文の枚数が変わる変更は、訪問ごとに見積もりの上位この数だけ組にする
const GAP: f64 = 0.75; // 山登りの結果が最高からこの範囲の組と、条件に合わなかった組だけ、さらに探す
const KICKS: usize = 50; // 揺さぶりの回数
const STRENGTHS: [usize; 3] = [2, 3, 4]; // 揺さぶりで取り方を変える訪問の数
// 3色のデッキで調べる基本土地の配分: 主な色どうしの差の上限と、タッチの色の枚数の上限。2色まではすべて調べる。
const SPREAD: usize = 6;
const SPLASH: usize = 5;
/// 入れないカード（CASTABLE）の色マナがそろわない見込みに足す値。和のうち見込みの分より大きいので、和から枚数が分かる。
const UNCAST: f64 = 100.0;
const NONE: u32 = u32::MAX;

/// Python の max(a, b): b が大きいときだけ b。
fn max(a: f64, b: f64) -> f64 {
    if b > a { b } else { a }
}

/// 訪問ごとの取り方: 取るカード（0〜2枚、昇順）。並びは Python のタプルと同じ。
#[derive(Clone, Copy, PartialEq, Eq, Hash, Debug)]
pub struct Choice {
    cards: [Card; 2],
    len: u8,
}

impl Choice {
    pub const NONE: Choice = Choice {
        cards: [0; 2],
        len: 0,
    };

    pub fn one(card: Card) -> Choice {
        Choice {
            cards: [card, 0],
            len: 1,
        }
    }

    pub fn two(a: Card, b: Card) -> Choice {
        Choice {
            cards: [a.min(b), a.max(b)],
            len: 2,
        }
    }

    pub fn cards(&self) -> &[Card] {
        &self.cards[..self.len as usize]
    }
}

impl Ord for Choice {
    fn cmp(&self, other: &Self) -> Ordering {
        self.cards().cmp(other.cards())
    }
}

impl PartialOrd for Choice {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}

/// 訪問ごとの取り方: 取らない、初回に1枚、初回と8手後に1枚ずつ。取るカードの組で重複を除く。
pub fn choices(table: &[Visit]) -> Vec<Vec<Choice>> {
    table
        .iter()
        .map(|v| {
            let mut out = vec![Choice::NONE];
            out.extend(v.pack.iter().map(|&a| Choice::one(a)));
            out.extend(v.pairs.iter().map(|&(a, b)| Choice::two(a, b)));
            out.sort_unstable();
            out.dedup();
            out
        })
        .collect()
}

/// 高々6枚のカードの並び（1〜3訪問の変更で抜ける・加わるカード）。
#[derive(Clone, Copy, Default)]
struct Few {
    cards: [Card; 6],
    len: usize,
}

impl Few {
    fn push(&mut self, card: Card) {
        self.cards[self.len] = card;
        self.len += 1;
    }

    fn as_slice(&self) -> &[Card] {
        &self.cards[..self.len]
    }

    /// start 以降で最初の card を除く。
    fn remove_from(&mut self, start: usize, card: Card) -> bool {
        match self.cards[start..self.len].iter().position(|&c| c == card) {
            Some(k) => {
                self.cards.copy_within(start + k + 1..self.len, start + k);
                self.len -= 1;
                true
            }
            None => false,
        }
    }
}

/// 取り方を old から new に変えたときに、デッキから抜けるカードと加わるカードを足す。
fn diff(old: &[Card], new: &[Card], removed: &mut Few, added: &mut Few) {
    let start = added.len;
    for &c in new {
        added.push(c);
    }
    for &c in old {
        if !added.remove_from(start, c) {
            removed.push(c);
        }
    }
}

/// 基本土地以外の土地の組に対する、色源の数（Python の Mode.vectors の count）。
struct Counts {
    splits: usize,
    /// 記号ごと・基本土地の配分ごとの色源の数。
    count: Vec<usize>,
}

/// 主な色、タッチの色、土地の枚数を決めたときの、使えるカードと推定勝率の計算。
///
/// 基本土地の色の配分は、色マナが最もそろう配分を選ぶ。
pub struct Mode {
    /// 主な色。
    pub colors: String,
    /// デッキの色。主な色、タッチの色の順。
    used: Vec<char>,
    bits: [u8; 3],
    pub lands: usize,
    pub size: usize,
    slope: f64,
    base: f64,
    per_average: f64,
    pub spells: Vec<Card>,
    pub nonbasic: Vec<Card>,
    keys: Vec<Key>,
    pay: usize,
    mem: usize,
    stk: usize,
    /// カードID → 番号（spells, nonbasic の順）。使えないカードは NONE。
    slots: Vec<u32>,
    /// 番号ごとの、基本土地の配分によらない特徴（幅 stk）。
    fixed: Vec<f64>,
    /// 基本土地の配分によらない列のうち、整数だけでない列（点数など）。整数だけの列の和は足す順によらず
    /// 誤差がないので、行ごと足し引きしてよい。
    inexact: Vec<usize>,
    /// 番号ごとの、必要な色マナ（記号の番号, 数）と色マナがそろうのを待つ枚数。
    needs: Vec<Vec<(usize, usize)>>,
    draws: Vec<usize>,
    /// 番号ごとの、土地か、出せる色、色源の数の組（signature）への寄与。
    land: Vec<bool>,
    sources: Vec<u8>,
    contrib: Vec<u128>,
    /// 基本土地の枚数ごとの、調べる配分（used の順の枚数）と、その基本土地の名前の種類。
    splits: Vec<Vec<[usize; 3]>>,
    basic_names: Vec<Vec<f64>>,
    /// 基本土地だけのときの配分のうち、値の見積もりに使うものの番号。
    even: usize,
}

impl Mode {
    /// seen は取れるカードID（昇順で重複なし）。
    pub fn new(seen: &[Card], colors: &str, touch: &str, lands: usize) -> Result<Mode, String> {
        let d = data();
        let m = &d.model;
        let own = m.color(colors).unwrap_or(m.others());
        let more = lands as f64 - 17.0;
        let used: Vec<char> = colors.chars().chain(touch.chars()).collect();
        let bits = std::array::from_fn(|k| used.get(k).map_or(0, |&c| color_bit(c)));
        let mask = bits[0] | bits[1] | bits[2];
        let main = colors.chars().fold(0, |bits, c| bits | color_bit(c));
        let slope =
            py_sum(colors.chars().map(|c| m.heavy[COLORS.find(c).unwrap()])) / colors.len() as f64;
        // 平均マナ総量によらない部分の合計と、平均マナ総量が1増えるごとの値。
        let (worth, usual) = (&m.lands, &m.stuck_usual);
        let base = m.average - m.deck_mean - own.mean + own.points - slope * own.heavy
            + worth[0]
            + worth[1] * more
            + worth[2] * (more * more)
            - m.stuck_points * (usual[0] + usual[1] * more + usual[2] * (more * more))
            + m.third.points * ((used.len() >= 3) as u8 as f64 - m.third.mean);
        let per_average = more * (worth[3] - m.stuck_points * usual[3]);
        let traits = &d.traits;
        let castable = |c: Card| {
            traits[c as usize]
                .needs
                .iter()
                .all(|(key, _)| key.bits & mask != 0)
        };
        let spells: Vec<Card> = seen
            .iter()
            .copied()
            .filter(|&c| !traits[c as usize].land && castable(c))
            .collect();
        // 起動型能力のコストの色がすべて主な色で、色マナを出すならデッキの色を1色以上出す土地（best_deck.py の usable）。
        let usable = |c: Card| {
            let t = &traits[c as usize];
            t.uses & !main == 0 && (t.sources == 0 || t.sources & mask != 0)
        };
        let nonbasic: Vec<Card> = seen
            .iter()
            .copied()
            .filter(|&c| traits[c as usize].land && !d.basic.contains(&c) && usable(c))
            .collect();
        let mut keys: Vec<Key> = spells
            .iter()
            .flat_map(|&c| traits[c as usize].needs.iter().map(|(k, _)| k.clone()))
            .collect();
        keys.sort();
        keys.dedup();
        if keys.len() > 20 {
            return Err("色マナの記号の種類が多すぎます".to_string());
        }
        // 特徴: 点数、ターン、重いカード、クリーチャー、2マナ以下、マナ総量、デッキの色ごとの必要なカード、
        // テーマごとの見返りと素材、基本土地の配分ごとの色マナがそろわない見込み。
        let pay = 6 + used.len();
        let mem = pay + THEMES.len();
        let stk = mem + THEMES.len();
        let mut slots = vec![NONE; d.cards.len()];
        let mut fixed = Vec::new();
        let (mut needs, mut draws, mut land, mut sources) =
            (Vec::new(), Vec::new(), Vec::new(), Vec::new());
        for (slot, &c) in spells.iter().chain(&nonbasic).enumerate() {
            slots[c as usize] = slot as u32;
            let (t, card) = (&traits[c as usize], &d.cards[c as usize]);
            let spell = if t.land { 0.0 } else { 1.0 };
            let points = match m.cards[c as usize] {
                Some(p) => p + own.cards[c as usize].unwrap_or(0.0),
                None => 0.0,
            };
            let flag = |b: bool| if b { 1.0 } else { 0.0 };
            fixed.extend([
                points,
                t.turn as f64 * spell,
                flag(t.turn >= 5) * spell,
                flag(card.creature) * spell,
                flag(card.cmc <= 2.0) * spell,
                card.cmc * spell,
            ]);
            fixed.extend(used.iter().map(|&color| {
                flag(
                    !t.land
                        && t.needs
                            .iter()
                            .any(|(k, _)| k.text.len() == 1 && k.text.starts_with(color)),
                )
            }));
            fixed.extend(t.payoff.map(flag));
            fixed.extend(t.member.map(flag));
            let mut own_needs = Vec::new();
            for (key, n) in &t.needs {
                let k = keys
                    .binary_search(key)
                    .map_err(|_| format!("{} の色マナの記号を数えられません", card.name))?;
                own_needs.push((k, *n));
            }
            needs.push(own_needs);
            draws.push(d.draws[c as usize]);
            land.push(t.land);
            sources.push(t.sources);
        }
        let contrib = sources
            .iter()
            .zip(&land)
            .map(|(&bits, &land)| {
                let overlaps = keys
                    .iter()
                    .enumerate()
                    .filter(|(_, key)| land && bits & key.bits != 0);
                overlaps.map(|(k, _)| 1u128 << (6 * (k + 1))).sum()
            })
            .collect();
        let inexact = (0..stk)
            .filter(|&col| {
                !fixed.chunks(stk).all(|row: &[f64]| {
                    row[col].fract() == 0.0 && row[col].abs() < (1u64 << 31) as f64
                })
            })
            .collect();
        let (mains, touches) = (colors.len(), touch.len());
        let splits: Vec<Vec<[usize; 3]>> = (0..=lands).map(|n| splits(mains, touches, n)).collect();
        let names = |split: &[usize; 3]| split.iter().filter(|&&n| n > 0).count() as f64;
        let basic_names = splits
            .iter()
            .map(|s| s.iter().map(names).collect())
            .collect();
        // タッチの色は3枚ずつ、主な色は残りを等分した枚数。割り切れない分は前の色に足す。
        let even = std::array::from_fn(|k| match k {
            k if k < mains => (lands - 3 * touches + mains - 1 - k) / mains,
            k if k < used.len() => 3,
            _ => 0,
        });
        let even = splits[lands].iter().position(|split| *split == even);
        Ok(Mode {
            colors: colors.to_string(),
            used,
            bits,
            lands,
            size: DECK - lands,
            slope,
            base,
            per_average,
            spells,
            nonbasic,
            keys,
            pay,
            mem,
            stk,
            slots,
            fixed,
            inexact,
            needs,
            draws,
            land,
            sources,
            contrib,
            splits,
            basic_names,
            even: even.ok_or("基本土地を等分した配分がありません")?,
        })
    }

    fn slot(&self, card: Card) -> usize {
        self.slots[card as usize] as usize
    }

    fn usable(&self, card: Card) -> bool {
        self.slots[card as usize] != NONE
    }

    fn is_land(&self, card: Card) -> bool {
        self.land[self.slot(card)]
    }

    fn fixed_row(&self, slot: usize) -> &[f64] {
        &self.fixed[slot * self.stk..(slot + 1) * self.stk]
    }

    /// 基本土地以外の土地の組（重複を含む。枚数は土地の枚数以下）の、(基本土地の枚数, 記号ごとの色源の数)。
    /// 同じなら色源の数も特徴も同じ。6ビットずつ詰める（どれも土地の枚数以下で、桁はあふれない）。
    fn signature(&self, lands: &[Card]) -> u128 {
        lands
            .iter()
            .fold((self.lands - lands.len()) as u128, |signature, &c| {
                signature + self.contrib[self.slot(c)]
            })
    }

    /// 基本土地以外の土地の組（重複を含む。枚数は土地の枚数以下）に対する色源の数。
    fn counts(&self, lands: &[Card]) -> Counts {
        let splits = &self.splits[self.lands - lands.len()];
        let mut count = Vec::with_capacity(self.keys.len() * splits.len());
        for key in &self.keys {
            let n = lands
                .iter()
                .filter(|&&c| self.sources[self.slot(c)] & key.bits != 0)
                .count();
            let own = self.bits.map(|color| (key.bits & color != 0) as usize);
            count.extend(
                splits
                    .iter()
                    .map(|split| n + own[0] * split[0] + own[1] * split[1] + own[2] * split[2]),
            );
        }
        Counts {
            splits: splits.len(),
            count,
        }
    }

    /// 番号 slot のカードの、基本土地の配分 j での色マナがそろわない見込み。入れないカードなら UNCAST を足す。
    fn stuck(&self, slot: usize, counts: &Counts, j: usize) -> f64 {
        let d = data();
        let mut castable = 1.0;
        for &(k, n) in &self.needs[slot] {
            castable *= 1.0 - d.short40(counts.count[k * counts.splits + j], self.draws[slot], n);
        }
        1.0 - castable + if castable < CASTABLE { UNCAST } else { 0.0 }
    }

    /// 番号 slot のカードを1枚入れたときの値の見積もり。テーマと構成の範囲は見ず、基本土地の配分は even とする。
    fn worth(&self, slot: usize, counts: &Counts) -> f64 {
        let f = self.fixed_row(slot);
        f[0] + self.per_average * f[1] / self.size as f64
            + self.slope * f[2]
            + data().model.stuck_points * self.stuck(slot, counts, self.even)
    }

    /// 基本土地の配分ごとの、カードごとの色マナがそろわない見込みの表。
    fn table(&self, counts: &Counts) -> Table {
        let slots = self.needs.len();
        let mut rows = Vec::with_capacity(slots * counts.splits);
        for slot in 0..slots {
            rows.extend((0..counts.splits).map(|j| self.stuck(slot, counts, j)));
        }
        Table {
            splits: counts.splits,
            rows,
        }
    }

    /// (推定勝率, 条件から外れた枚数, 基本土地の配分の番号)。
    fn score(&self, total: &[f64], names: usize, count: usize) -> (f64, f64, usize) {
        let m = &data().model;
        let kinds = &self.basic_names[self.lands - count];
        let coef = m.stuck_points;
        let named = m.themes[NAMED].points * total[self.pay + NAMED];
        let (mut split, mut best) = (0, f64::NAN);
        for (j, &k) in kinds.iter().enumerate() {
            let value = coef * total[self.stk + j] + named * k;
            if j == 0 || value > best {
                (split, best) = (j, value);
            }
        }
        let uncast = (total[self.stk + split] / UNCAST) as i32 as f64; // 入れないカードの枚数
        let (heavy, size) = (total[2], self.size as f64);
        let mut win = self.base
            + total[0]
            + self.per_average * (total[1] / size - 3.0)
            + (best - coef * (UNCAST * uncast))
            + self.slope * heavy.clamp(1.0, 8.0)
            - named * kinds[split];
        let mains = self.colors.len();
        let mut colors = 0.0;
        for (i, &n) in total[6..self.pay].iter().enumerate() {
            colors += if i < mains {
                max(0.0, 4.0 - n)
            } else {
                max(max(0.0, 1.0 - n), n - TOUCH as f64)
            };
        }
        let mut off = max(max(0.0, CREATURES.0 - total[3]), total[3] - CREATURES.1)
            + max(max(0.0, CHEAP.0 - total[4]), total[4] - CHEAP.1)
            + max(max(0.0, HEAVY.0 - heavy), heavy - HEAVY.1)
            + max(
                max(0.0, AVERAGE.0 * size - total[5]),
                total[5] - AVERAGE.1 * size,
            )
            + colors
            + uncast;
        for (t, (theme, &(payoffs, members))) in m.themes.iter().zip(&THEME_LIMITS).enumerate() {
            let payoff = total[self.pay + t];
            let member = if t == NAMED {
                names as f64 + kinds[split]
            } else {
                total[self.mem + t]
            };
            let used = if payoff > 0.0 { 1.0 } else { 0.0 };
            win += theme.points * payoff * (member - theme.mean);
            off += max(0.0, payoff - payoffs) + used * max(0.0, member - members);
        }
        (win, off, split)
    }

    /// deck_winrate に渡すカードIDのリスト（基本土地を含む40枚）。
    pub fn ids(&self, cards: &[Card], split: usize) -> Vec<Card> {
        let basic = &data().basic;
        let basics = self.lands - cards.iter().filter(|&&c| self.is_land(c)).count();
        let mut ids = cards.to_vec();
        for (&color, n) in self.used.iter().zip(self.splits[basics][split]) {
            let color = basic[COLORS.find(color).unwrap()];
            ids.extend(std::iter::repeat_n(color, n));
        }
        ids
    }
}

/// デッキの色の組: 主な色とタッチの色。
fn roles() -> Vec<(String, String)> {
    let names = |bits: u32| -> String {
        let colors = COLORS.chars().enumerate();
        colors
            .filter(|(k, _)| bits >> k & 1 != 0)
            .map(|(_, c)| c)
            .collect()
    };
    let used = (1..32u32).filter(|used| used.count_ones() <= COLORED);
    let split = |used: u32| (1..=used).filter(move |main| main & !used == 0);
    used.flat_map(|used| split(used).map(move |main| (main, used & !main)))
        .map(|(main, touch)| (names(main), names(touch)))
        .collect()
}

/// 主な色 mains 色とタッチの色 touches 色のデッキの、基本土地 basics 枚の調べる配分（色ごとの枚数）。
fn splits(mains: usize, touches: usize, basics: usize) -> Vec<[usize; 3]> {
    let used = mains + touches;
    let all = (0..=basics).flat_map(|a| (0..=basics - a).map(move |b| [a, b, basics - a - b]));
    all.filter(|split| {
        let (main, touch) = split[..used].split_at(mains);
        let spread = main.iter().max().unwrap() - main.iter().min().unwrap();
        split[used..].iter().all(|&n| n == 0)
            && (used < 3 || spread <= SPREAD && touch.iter().all(|&n| n <= SPLASH))
    })
    .collect()
}

/// Python 3.12 以降の sum() と同じ補正つきの和（1列ぶん）。
#[derive(Clone, Copy, Default)]
struct Sum {
    sum: f64,
    error: f64,
}

impl Sum {
    #[inline]
    fn add(&mut self, x: f64) {
        let t = self.sum + x;
        if self.sum.abs() >= x.abs() {
            self.error += (self.sum - t) + x;
        } else {
            self.error += (x - t) + self.sum;
        }
        self.sum = t;
    }

    fn value(&self) -> f64 {
        if self.error != 0.0 && self.error.is_finite() {
            self.sum + self.error
        } else {
            self.sum
        }
    }
}

/// cards のうち色マナの記号のあるカードの、表の行を順に sums に足す。
/// 記号のないカードの行は 0.0 で、足しても和が変わらない（和は -0.0 にならない）。
fn add_stuck(mode: &Mode, table: &Table, cards: &[Card], sums: &mut [Sum]) {
    for &c in cards {
        let slot = mode.slot(c);
        if !mode.needs[slot].is_empty() {
            for (sum, &x) in sums.iter_mut().zip(table.row(slot)) {
                sum.add(x);
            }
        }
    }
}

/// 浮動小数点数の降順に並ぶ整数（-0.0 と 0.0 は同じ。NaN はない）。
fn descending(x: f64) -> u64 {
    let bits = if x == 0.0 { 0 } else { x.to_bits() };
    if bits >> 63 == 1 {
        bits
    } else {
        !bits ^ (1 << 63)
    }
}

fn distinct(cards: &[Card]) -> usize {
    cards
        .iter()
        .enumerate()
        .filter(|&(k, c)| !cards[..k].contains(c))
        .count()
}

/// 基本土地の配分ごとの、カードごとの色マナがそろわない見込み（番号ごとに幅 splits の行）。
struct Table {
    splits: usize,
    rows: Vec<f64>,
}

impl Table {
    fn row(&self, slot: usize) -> &[f64] {
        &self.rows[slot * self.splits..(slot + 1) * self.splits]
    }
}

/// 探索の表引き（u128 のキー）に使う、軽いハッシュ。
#[derive(Default)]
struct Fx(u64);

impl Hasher for Fx {
    fn write(&mut self, bytes: &[u8]) {
        for &b in bytes {
            self.write_u64(b as u64);
        }
    }

    fn write_u64(&mut self, n: u64) {
        self.0 = self.0.wrapping_add(n).wrapping_mul(0xf135_7aea_2e62_a9c5);
    }

    fn write_u128(&mut self, n: u128) {
        self.write_u64(n as u64);
        self.write_u64((n >> 64) as u64);
    }

    fn finish(&self) -> u64 {
        self.0.rotate_left(26)
    }
}

/// 訪問ごとの取り方（番号）と、そのデッキの推定勝率。
pub struct State {
    pub pick: Vec<usize>,
    pub cards: Vec<Card>,
    total: Vec<f64>,
    names: usize,
    count: usize,
    pub key: f64,
    pub win: f64,
    pub off: f64,
    pub split: usize,
    table: usize,
    /// 最初の k 枚までの、整数だけでない列（Mode::inexact）の途中の和（k = 0〜枚数）。
    prefix: Vec<Sum>,
    /// 探索の中で状態を区別する番号。
    id: u64,
}

impl State {
    fn prefix(&self, k: usize, width: usize) -> &[Sum] {
        &self.prefix[k * width..(k + 1) * width]
    }
}

/// 変更（訪問, 今の取り方, 新しい取り方）を1〜3個まとめたものと、その見積もり。
#[derive(Clone, Copy)]
struct Move {
    guess: f64,
    changes: [[u32; 3]; 3],
    len: u8,
}

impl Move {
    fn new(guess: f64, changes: &[[u32; 3]]) -> Move {
        let mut out = Move {
            guess,
            changes: [[0; 3]; 3],
            len: changes.len() as u8,
        };
        out.changes[..changes.len()].copy_from_slice(changes);
        out
    }

    fn changes(&self) -> &[[u32; 3]] {
        &self.changes[..self.len as usize]
    }
}

/// 探索用の値（推定勝率 − 罰則）、推定勝率、条件から外れた枚数、基本土地の配分の番号。
type Value = (f64, f64, f64, usize);

/// 主な色、タッチの色、土地の枚数を決めたときの探索。呪文の枚数を保ったまま、1〜3訪問の取り方を変えて推定勝率を上げる。
pub struct Search {
    pub mode: Mode,
    pub options: Vec<Vec<Choice>>,
    spells: Vec<Vec<u8>>,
    empty: Vec<usize>,
    ban: Option<usize>, // 見返りを使わせないテーマ
    /// 色源の数の組（signature）ごとの、色マナがそろわない見込みの表。
    tables: Vec<Table>,
    by_signature: HashMap<u128, usize, BuildHasherDefault<Fx>>,
    /// 作った状態の数（State::id）。
    states: u64,
    /// 以下は状態 near_state についての途中の和（状態が変わったら捨てる）。
    near_state: u64,
    /// state.cards の、色源の数の組ごとの、先頭 k 枚までの色マナがそろわない見込みの途中の和
    /// （near_pool の番号。中身は表の番号と、k = 0〜枚数のそれぞれ幅 splits の和）。
    near: HashMap<u128, usize, BuildHasherDefault<Fx>>,
    near_pool: Vec<(usize, Vec<Sum>)>,
    /// state.cards から色マナの記号のあるカードを除いた残りの、(色源の数の組, 除いたカード) ごとの
    /// 色マナがそろわない見込みの途中の和（mid_sums の位置）。
    mid: HashMap<(u128, u128), usize, BuildHasherDefault<Fx>>,
    mid_sums: Vec<Sum>,
}

/// 探索の作業領域（呼ぶたびに確保し直さないため）。
#[derive(Default)]
struct Scratch {
    cards: Vec<Card>,
    rest: Vec<Card>,
    lands: Vec<Card>,
    total: Vec<f64>,
    sums: Vec<Sum>,
}

impl Search {
    pub fn new(mode: Mode, options: &[Vec<Choice>]) -> Search {
        let options: Vec<Vec<Choice>> = options
            .iter()
            .map(|opts| {
                opts.iter()
                    .copied()
                    .filter(|o| o.cards().iter().all(|&c| mode.usable(c)))
                    .collect()
            })
            .collect();
        let spells = options
            .iter()
            .map(|opts| {
                opts.iter()
                    .map(|o| o.cards().iter().filter(|&&c| !mode.is_land(c)).count() as u8)
                    .collect()
            })
            .collect();
        let empty = options
            .iter()
            .map(|opts| {
                opts.iter()
                    .position(|o| o.len == 0)
                    .expect("取らない取り方がありません")
            })
            .collect();
        Search {
            mode,
            options,
            spells,
            empty,
            ban: None,
            tables: Vec::new(),
            by_signature: HashMap::default(),
            states: 0,
            near_state: 0,
            near: HashMap::default(),
            near_pool: Vec::new(),
            mid: HashMap::default(),
            mid_sums: Vec::new(),
        }
    }

    fn option(&self, v: usize, j: usize) -> &[Card] {
        self.options[v][j].cards()
    }

    fn value(&self, total: &[f64], names: usize, count: usize) -> Value {
        if count > self.mode.lands {
            return (f64::NEG_INFINITY, f64::NEG_INFINITY, f64::INFINITY, 0);
        }
        let (win, mut off, split) = self.mode.score(total, names, count);
        if let Some(ban) = self.ban {
            off += total[self.mode.pay + ban];
        }
        (win - PENALTY * off, win, off, split)
    }

    /// 色源の数の組 signature（基本土地以外の土地の組 lands）に対する表の番号。初めての組なら表を作る。
    fn table(&mut self, signature: u128, lands: &[Card]) -> usize {
        if let Some(&table) = self.by_signature.get(&signature) {
            return table;
        }
        self.tables.push(self.mode.table(&self.mode.counts(lands)));
        self.by_signature.insert(signature, self.tables.len() - 1);
        self.tables.len() - 1
    }

    /// 取り方 pick のデッキ（基本土地を除く）。特徴の和は列ごとに py_sum（Python の Mode.total）。
    fn state(&mut self, pick: Vec<usize>) -> State {
        let cards: Vec<Card> = pick
            .iter()
            .enumerate()
            .flat_map(|(v, &j)| self.option(v, j).iter().copied())
            .collect();
        let mode = &self.mode;
        let width = mode.inexact.len();
        let mut total = vec![0.0; mode.stk];
        let mut sums = vec![Sum::default(); width];
        let mut prefix = Vec::with_capacity((cards.len() + 1) * width);
        prefix.extend_from_slice(&sums);
        for &c in &cards {
            let row = mode.fixed_row(mode.slot(c));
            for (x, &y) in total.iter_mut().zip(row) {
                *x += y;
            }
            for (sum, &col) in sums.iter_mut().zip(&mode.inexact) {
                sum.add(row[col]);
            }
            prefix.extend_from_slice(&sums);
        }
        for (sum, &col) in sums.iter().zip(&mode.inexact) {
            total[col] = sum.value();
        }
        let lands: Vec<Card> = cards.iter().copied().filter(|&c| mode.is_land(c)).collect();
        let (names, count) = (distinct(&lands), lands.len());
        let table = self.table(self.mode.signature(&lands), &lands);
        let (mode, rows) = (&self.mode, &self.tables[table]);
        let mut stuck = vec![Sum::default(); rows.splits];
        add_stuck(mode, rows, &cards, &mut stuck);
        total.extend(stuck.iter().map(Sum::value));
        let (key, win, off, split) = self.value(&total, names, count);
        self.states += 1;
        State {
            pick,
            cards,
            total,
            names,
            count,
            key,
            win,
            off,
            split,
            table,
            prefix,
            id: self.states,
        }
    }

    /// 状態 state の cards の、色源の数の組 signature（基本土地以外の土地の組 lands）での、先頭 k 枚までの
    /// 色マナがそろわない見込みの途中の和（near_pool の番号）。
    fn near(&mut self, state: &State, signature: u128, lands: &[Card]) -> usize {
        if self.near_state != state.id {
            self.near_state = state.id;
            self.near.clear();
            self.mid.clear();
            self.mid_sums.clear();
        }
        if let Some(&k) = self.near.get(&signature) {
            return k;
        }
        let table = self.table(signature, lands);
        let k = self.near.len();
        if k == self.near_pool.len() {
            self.near_pool.push((0, Vec::new()));
        }
        let (mode, rows) = (&self.mode, &self.tables[table]);
        let (own, prefix) = &mut self.near_pool[k];
        *own = table;
        prefix.clear();
        prefix.resize(rows.splits, Sum::default());
        for &c in &state.cards {
            let last = prefix.len() - rows.splits;
            prefix.extend_from_within(last..);
            add_stuck(mode, rows, &[c], &mut prefix[last + rows.splits..]);
        }
        self.near.insert(signature, k);
        k
    }

    /// state.cards から removed を除き added を足した scratch.cards の特徴の和を scratch.total に入れ、
    /// 基本土地以外の土地の名前の種類と枚数を返す。
    ///
    /// 全部を足し直すのと同じ値を求める。整数だけの列は足し引きで、ほかの列は state.cards と先頭が同じ部分の
    /// 途中の和から。色マナがそろわない見込みは、色マナの記号のあるカードだけを順に足した和なので、
    /// state.cards から除く記号のあるカードが同じなら、残りの和を使い回して added の分を足す。
    fn total_changed(
        &mut self,
        state: &State,
        removed: &[Card],
        added: &[Card],
        scratch: &mut Scratch,
    ) -> (usize, usize) {
        let Scratch {
            cards,
            rest,
            lands,
            total,
            sums,
        } = scratch;
        let mode = &self.mode;
        total.clear();
        total.extend_from_slice(&state.total[..mode.stk]);
        for &c in added {
            for (x, &y) in total.iter_mut().zip(mode.fixed_row(mode.slot(c))) {
                *x += y;
            }
        }
        for &c in removed {
            for (x, &y) in total.iter_mut().zip(mode.fixed_row(mode.slot(c))) {
                *x -= y;
            }
        }
        let same = cards
            .iter()
            .zip(&state.cards)
            .take_while(|(a, b)| a == b)
            .count();
        sums.clear();
        sums.extend_from_slice(state.prefix(same, mode.inexact.len()));
        for &c in &cards[same..] {
            let row = mode.fixed_row(mode.slot(c));
            for (sum, &col) in sums.iter_mut().zip(&mode.inexact) {
                sum.add(row[col]);
            }
        }
        for (sum, &col) in sums.iter().zip(&mode.inexact) {
            total[col] = sum.value();
        }
        lands.clear();
        lands.extend(cards.iter().copied().filter(|&c| mode.is_land(c)));
        let signature = mode.signature(lands);
        let k = self.near(state, signature, lands);
        let (mode, (table, prefix)) = (&self.mode, &self.near_pool[k]);
        let (rows, splits) = (&self.tables[*table], self.tables[*table].splits);
        // 除く、色マナの記号のあるカード（昇順に16ビットずつ詰める）。
        let mut gone = [0; 6];
        let mut n = 0;
        for &c in removed
            .iter()
            .filter(|&&c| !mode.needs[mode.slot(c)].is_empty())
        {
            gone[n] = c;
            n += 1;
        }
        gone[..n].sort_unstable();
        let key = (
            signature,
            gone[..n]
                .iter()
                .fold(0, |key, &c| key << 16 | (c as u128 + 1)),
        );
        let start = match self.mid.get(&key) {
            Some(&start) => start,
            None => {
                rest.clear();
                rest.extend_from_slice(&state.cards);
                for &c in &gone[..n] {
                    let k = rest.iter().position(|&x| x == c).unwrap();
                    rest.remove(k);
                }
                let same = rest
                    .iter()
                    .zip(&state.cards)
                    .take_while(|(a, b)| a == b)
                    .count();
                let start = self.mid_sums.len();
                self.mid_sums
                    .extend_from_slice(&prefix[same * splits..(same + 1) * splits]);
                add_stuck(mode, rows, &rest[same..], &mut self.mid_sums[start..]);
                self.mid.insert(key, start);
                start
            }
        };
        sums.clear();
        sums.extend_from_slice(&self.mid_sums[start..start + splits]);
        add_stuck(mode, rows, added, sums);
        total.extend(sums.iter().map(Sum::value));
        (distinct(lands), lands.len())
    }

    /// 取り方を変えたときの探索用の値（推定勝率 − 範囲外の罰則）。
    fn evaluate(&mut self, state: &State, changes: &[[u32; 3]], scratch: &mut Scratch) -> f64 {
        let (mut removed, mut added) = (Few::default(), Few::default());
        for &[v, i, j] in changes {
            diff(
                self.option(v as usize, i as usize),
                self.option(v as usize, j as usize),
                &mut removed,
                &mut added,
            );
        }
        if removed
            .as_slice()
            .iter()
            .chain(added.as_slice())
            .any(|&c| self.mode.is_land(c))
        {
            let cards = &mut scratch.cards;
            cards.clear();
            cards.extend_from_slice(&state.cards);
            for &c in removed.as_slice() {
                let k = cards.iter().position(|&x| x == c).unwrap();
                cards.remove(k);
            }
            cards.extend_from_slice(added.as_slice());
            if cards.iter().filter(|&&c| self.mode.is_land(c)).count() > self.mode.lands {
                return f64::NEG_INFINITY; // 基本土地の枚数が負になる
            }
            let (names, count) =
                self.total_changed(state, removed.as_slice(), added.as_slice(), scratch);
            return self.value(&scratch.total, names, count).0;
        }
        let (mode, table) = (&self.mode, &self.tables[state.table]);
        let total = &mut scratch.total;
        total.clear();
        total.extend_from_slice(&state.total);
        let (fixed, stuck) = total.split_at_mut(mode.stk);
        for &c in added.as_slice() {
            let slot = mode.slot(c);
            for (x, y) in fixed.iter_mut().zip(mode.fixed_row(slot)) {
                *x += y;
            }
            for (x, y) in stuck.iter_mut().zip(table.row(slot)) {
                *x += y;
            }
        }
        for &c in removed.as_slice() {
            let slot = mode.slot(c);
            for (x, y) in fixed.iter_mut().zip(mode.fixed_row(slot)) {
                *x -= y;
            }
            for (x, y) in stuck.iter_mut().zip(table.row(slot)) {
                *x -= y;
            }
        }
        self.value(&scratch.total, state.names, state.count).0
    }

    /// カードを1枚加えたとき・抜いたときの値の変化（番号ごと）。範囲外のときは罰則も含める。
    fn marginals(
        &mut self,
        state: &State,
        scratch: &mut Scratch,
    ) -> (Vec<Option<f64>>, Vec<Option<f64>>) {
        let part = |v: Value| if state.off != 0.0 { v.0 } else { v.1 };
        let now = if state.off != 0.0 {
            state.key
        } else {
            state.win
        };
        let slots = self.mode.needs.len();
        let (mut add, mut remove) = (vec![None; slots], vec![None; slots]);
        let mut t = state.total.clone();
        {
            let (mode, table) = (&self.mode, &self.tables[state.table]);
            let row = |slot: usize, t: &mut [f64], sign: f64| {
                let (fixed, stuck) = t.split_at_mut(mode.stk);
                let (total_fixed, total_stuck) = state.total.split_at(mode.stk);
                for ((x, &y), &z) in fixed.iter_mut().zip(total_fixed).zip(mode.fixed_row(slot)) {
                    *x = if sign > 0.0 { y + z } else { y - z };
                }
                for ((x, &y), &z) in stuck.iter_mut().zip(total_stuck).zip(table.row(slot)) {
                    *x = if sign > 0.0 { y + z } else { y - z };
                }
            };
            for &c in &mode.spells {
                let slot = mode.slot(c);
                row(slot, &mut t, 1.0);
                add[slot] = Some(part(self.value(&t, state.names, state.count)) - now);
            }
            for (k, &c) in state.cards.iter().enumerate() {
                let slot = mode.slot(c);
                if !mode.land[slot] && !state.cards[..k].contains(&c) {
                    row(slot, &mut t, -1.0);
                    remove[slot] = Some(part(self.value(&t, state.names, state.count)) - now);
                }
            }
        }
        if state.count < self.mode.lands {
            for k in 0..self.mode.nonbasic.len() {
                let c = self.mode.nonbasic[k];
                scratch.cards.clear();
                scratch.cards.extend_from_slice(&state.cards);
                scratch.cards.push(c);
                let (names, count) = self.total_changed(state, &[], &[c], scratch);
                add[self.mode.slot(c)] = Some(part(self.value(&scratch.total, names, count)) - now);
            }
        }
        for (k, &c) in state.cards.iter().enumerate() {
            if self.mode.is_land(c) && !state.cards[..k].contains(&c) {
                scratch.cards.clear();
                scratch.cards.extend_from_slice(&state.cards[..k]);
                scratch.cards.extend_from_slice(&state.cards[k + 1..]);
                let (names, count) = self.total_changed(state, &[c], &[], scratch);
                remove[self.mode.slot(c)] =
                    Some(part(self.value(&scratch.total, names, count)) - now);
            }
        }
        (add, remove)
    }

    /// 候補の変更と、1枚ずつの変化の和で見積もった値。見積もりが -MARGIN 以上のものを、高い順に返す。
    ///
    /// 呪文の枚数が変わる変更は、逆に変わる別の訪問（1〜2か所）の変更と組にして枚数を保つ。
    fn moves(&mut self, state: &State, scratch: &mut Scratch) -> Vec<Move> {
        let (add, remove) = self.marginals(state, scratch);
        let mode = &self.mode;
        // 見積もりが -MARGIN より低い変更は確かめないので、最初から入れない（残りの順は変わらない）。
        let mut moves = Vec::new();
        let mut push = |guess: f64, changes: &[[u32; 3]]| {
            if guess >= -MARGIN {
                moves.push(Move::new(guess, changes));
            }
        };
        // 呪文の枚数の変化 -2, -1, 1, 2 ごとの (見積もり, [訪問, 今, 新])。
        let mut by_change: [Vec<(f64, [u32; 3])>; 4] = Default::default();
        let index = |change: i32| (change + 2 - (change > 0) as i32) as usize;
        for (v, &i) in state.pick.iter().enumerate() {
            let (old, base) = (self.option(v, i), self.spells[v][i] as i32);
            let mut here: [Vec<(f64, [u32; 3])>; 4] = Default::default();
            for (j, new) in self.options[v].iter().enumerate() {
                if j == i {
                    continue;
                }
                let (mut removed, mut added) = (Few::default(), Few::default());
                diff(old, new.cards(), &mut removed, &mut added);
                if added
                    .as_slice()
                    .iter()
                    .any(|&c| add[mode.slot(c)].is_none())
                {
                    continue;
                }
                let guess = py_sum(added.as_slice().iter().map(|&c| add[mode.slot(c)].unwrap()))
                    + py_sum(
                        removed
                            .as_slice()
                            .iter()
                            .map(|&c| remove[mode.slot(c)].unwrap()),
                    );
                let change = [v as u32, i as u32, j as u32];
                match self.spells[v][j] as i32 - base {
                    0 => push(guess, &[change]),
                    d => here[index(d)].push((guess, change)),
                }
            }
            for (found, all) in here.iter_mut().zip(&mut by_change) {
                // sorted(found, reverse=True): 見積もりの高い順、同じなら新しい取り方の番号の大きい順。
                found.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap().then(b.1[2].cmp(&a.1[2])));
                all.extend(found.iter().take(TOP));
            }
        }
        for d in [1, 2] {
            for &(g1, c1) in &by_change[index(d)] {
                for &(g2, c2) in &by_change[index(-d)] {
                    if c1[0] != c2[0] {
                        push(g1 + g2, &[c1, c2]);
                    }
                }
            }
        }
        // 2枚変わる変更は、1枚ずつ逆に変わる2か所とも組にする（見積もりの最も高い組だけ）。
        for sign in [1, -1] {
            let mut ones = by_change[index(-sign)].clone();
            ones.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap().then(b.1.cmp(&a.1)));
            for &(guess, change) in &by_change[index(2 * sign)] {
                let (mut guess, mut changes) = (guess, vec![change]);
                for &(g, c) in &ones {
                    if changes.iter().all(|other| other[0] != c[0]) {
                        guess += g;
                        changes.push(c);
                        if changes.len() == 3 {
                            push(guess, &changes);
                            break;
                        }
                    }
                }
            }
        }
        // 見積もりの高い順。同じ見積もりは入れた順（安定な並べ替えと同じ）。
        let mut order: Vec<(u64, u32)> = moves
            .iter()
            .enumerate()
            .map(|(k, m)| (descending(m.guess), k as u32))
            .collect();
        order.sort_unstable();
        order.iter().map(|&(_, k)| moves[k as usize]).collect()
    }

    /// 見積もりの高い順に変更を確かめ、上がるものを採る。上がらなくなるまで繰り返す。
    pub fn climb(&mut self, pick: Vec<usize>) -> State {
        let mut state = self.state(pick);
        let mut scratch = Scratch::default();
        let mut improved = true;
        while improved {
            improved = false;
            for m in self.moves(&state, &mut scratch) {
                let changes = m.changes();
                if changes
                    .iter()
                    .all(|&[v, i, _]| state.pick[v as usize] == i as usize)
                    && self.evaluate(&state, changes, &mut scratch) > state.key + 1e-9
                {
                    let mut pick = state.pick.clone();
                    for &[v, _, j] in changes {
                        pick[v as usize] = j as usize;
                    }
                    state = self.state(pick);
                    improved = true;
                }
            }
        }
        state
    }

    /// 初期デッキ: カードごとの値の和が最大になる取り方（動的計画法）と、その推定勝率の見積もり。
    /// テーマと構成の範囲は見ないが、タッチの色ごとのカードの枚数（1〜TOUCH 枚）は守る。組めなければ None。
    pub fn initial(&self) -> Option<(f64, Vec<usize>)> {
        let mode = &self.mode;
        let (counts, mains) = (mode.counts(&[]), mode.colors.len());
        // 枚数の組を1つの整数にする: 呪文の枚数 × unit + タッチの色ごとの枚数（8進の1桁ずつ。TOUCH を超えた桁は over と重なる）
        let touches = mode.used.len() - mains;
        let unit = 1usize << (3 * touches);
        let over: usize = (0..touches).map(|k| 4 << (3 * k)).sum();
        let mut value = vec![None; mode.spells.len() + mode.nonbasic.len()]; // 呪文ごとの、値と、増える枚数
        for &c in &mode.spells {
            let slot = mode.slot(c);
            let needs = &mode.fixed_row(slot)[6 + mains..mode.pay];
            let touch: usize = (0..touches).map(|k| (needs[k] as usize) << (3 * k)).sum();
            value[slot] = Some((mode.worth(slot, &counts), unit + touch));
        }
        let mut best = vec![f64::NEG_INFINITY; (mode.size + 1) * unit]; // 枚数の組ごとの、値の和の最大
        best[0] = 0.0;
        let mut back = Vec::new();
        for (v, options) in self.options.iter().enumerate() {
            let mut top = vec![(0, 0.0, self.empty[v])]; // 増える枚数ごとの、値の和が最大の取り方
            for (j, o) in options.iter().enumerate() {
                let cards = || o.cards().iter().map(|&c| value[mode.slot(c)]);
                if o.len == 0 || cards().any(|c| c.is_none()) {
                    continue;
                }
                let gain = py_sum(cards().flatten().map(|c| c.0));
                let step = cards().flatten().map(|c| c.1).sum::<usize>();
                match top.iter_mut().find(|t| t.0 == step) {
                    Some(t) if gain > t.1 => *t = (step, gain, j),
                    Some(_) => {}
                    None => top.push((step, gain, j)),
                }
            }
            let mut new = vec![f64::NEG_INFINITY; best.len()];
            let mut arg = vec![(0, 0); best.len()];
            for (n, &total) in best.iter().enumerate() {
                if total == f64::NEG_INFINITY {
                    continue; // ここまでの訪問では作れない枚数
                }
                for &(step, gain, j) in &top {
                    let to = n + step;
                    if to & over == 0 && to < new.len() && total + gain > new[to] {
                        new[to] = total + gain;
                        arg[to] = (n as u32, j as u32);
                    }
                }
            }
            best = new;
            back.push(arg);
        }
        let fits =
            |n: &usize| (0..touches).all(|k| n >> (3 * k) & 7 != 0) && best[*n] > f64::NEG_INFINITY;
        let ends = (mode.size * unit..best.len()).filter(fits);
        let mut n = ends.reduce(|a, b| if best[b] > best[a] { b } else { a })?;
        let guess = mode.base - mode.per_average * 3.0 + best[n];
        let mut pick = Vec::with_capacity(back.len());
        for arg in back.iter().rev() {
            let (previous, j) = arg[n];
            n = previous as usize;
            pick.push(j as usize);
        }
        pick.reverse();
        Some((guess, pick))
    }

    /// 揺さぶり: いくつかの訪問の取り方を無作為に変え、呪文の枚数を戻す。戻せないか、土地が多すぎれば None。
    fn kick(&self, pick: &[usize], rng: &mut PyRandom) -> Option<Vec<usize>> {
        let mut pick = pick.to_vec();
        for _ in 0..rng.choice(&STRENGTHS) {
            let v = rng.below(pick.len());
            pick[v] = rng.below(self.options[v].len());
        }
        let size = self.mode.size as i64;
        let mut count: i64 = pick
            .iter()
            .enumerate()
            .map(|(v, &j)| self.spells[v][j] as i64)
            .sum();
        for _ in 0..1000 {
            if count == size {
                let lands: usize = pick
                    .iter()
                    .enumerate()
                    .map(|(v, &j)| self.option(v, j).len() - self.spells[v][j] as usize)
                    .sum();
                return (lands <= self.mode.lands).then_some(pick);
            }
            let v = rng.below(pick.len());
            let now = self.spells[v][pick[v]];
            let better: Vec<usize> = (0..self.spells[v].len())
                .filter(|&j| {
                    if count < size {
                        self.spells[v][j] > now
                    } else {
                        self.spells[v][j] < now
                    }
                })
                .collect();
            if !better.is_empty() {
                pick[v] = rng.choice(&better);
                count += self.spells[v][pick[v]] as i64 - now as i64;
            }
        }
        None
    }
}

/// 訪問ごとの取り方から組める最高デッキ。主な色、タッチの色、土地の枚数の組のうち、見積もりの高いものだけで山登りし、
/// その上位の組だけ揺さぶりとテーマの入れ替えを加える。
pub fn search(options: &[Vec<Choice>], seed: i64) -> Result<(Search, State), String> {
    let mut rng = PyRandom::new(seed);
    let mut seen: Vec<Card> = options
        .iter()
        .flatten()
        .flat_map(|o| o.cards().iter().copied())
        .collect();
    seen.sort_unstable();
    seen.dedup();
    let mut starts = Vec::new();
    for (colors, touch) in roles() {
        for lands in LANDS {
            let s = Search::new(Mode::new(&seen, &colors, &touch, lands)?, options);
            starts.extend(s.initial().map(|(guess, pick)| (guess, pick, s)));
        }
    }
    starts.sort_by(|a, b| b.0.total_cmp(&a.0));
    let highest = starts.first().map(|start| start.0);
    let highest = highest.ok_or("3色までの40枚のデッキを組めるだけのカードがありません")?;
    let mut found: Vec<(Search, State)> = Vec::new();
    for (guess, pick, mut s) in starts {
        if guess < highest - NEAR && found.iter().any(|(_, state)| state.off == 0.0) {
            break;
        }
        let state = s.climb(pick);
        found.push((s, state));
    }
    let top = found
        .iter()
        .map(|(_, state)| state.key)
        .fold(f64::NEG_INFINITY, max);
    for (s, best) in &mut found {
        if best.key < top - GAP && best.off == 0.0 {
            continue;
        }
        for _ in 0..KICKS {
            if let Some(pick) = s.kick(&best.pick, &mut rng) {
                let state = s.climb(pick);
                if state.key > best.key + 1e-9 {
                    *best = state;
                }
            }
        }
        // テーマの見返りと素材をまとめて入れ替えないと抜け出せない形があるので、見返りを使わせずに探し直す。
        for t in 0..THEMES.len() {
            if best.total[s.mode.pay + t] != 0.0 {
                s.ban = Some(t);
                let banned = s.climb(best.pick.clone());
                s.ban = None;
                let state = s.climb(banned.pick);
                if state.key > best.key + 1e-9 {
                    *best = state;
                }
            }
        }
    }
    let mut chosen = 0;
    for (k, (_, state)) in found.iter().enumerate() {
        if state.key > found[chosen].1.key {
            chosen = k;
        }
    }
    Ok(found.swap_remove(chosen))
}
