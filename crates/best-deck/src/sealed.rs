//! シールドの最高デッキ: 1つのプールから組める、最も推定勝率の高いデッキを探す。使い方は docs/sealed.md を参照。
//!
//! 推定勝率の式は winrate、構成の範囲は卓の最高デッキ（search）と同じ。色の数は決めず、3色以上のデッキとタッチも探す。
//! 無作為に1か所ずつ変えていく焼きなましで探す。Python 版はない。

use crate::data::{Card, DECK, POOL, data, pool};
use crate::pyrandom::PyRandom;
use crate::search::{AVERAGE, CASTABLE, CHEAP, CREATURES, HEAVY, PENALTY, THEME_LIMITS};
use crate::winrate::{self, NAMED};
use crate::{columns, outline};

/// 土地以外のカードの枚数の下限と上限。土地は17枚か16枚になる。
const SPELLS: (usize, usize) = (23, 24);
/// 主な色の数の下限。主な色が1色のデッキは、シールドの実際のデッキの0.2%しかなく、推定勝率が当てにならない。
const MAIN: f64 = 2.0;
// 焼きなましの設定
const ROUNDS: usize = 40; // 何色でも使ってよい焼きなましの回数。ほかに、2色だけを使う焼きなましを、2色の組ごとに1回する
const STEPS: usize = 25_000; // 1回の焼きなましで、変えてみる回数
const HOT: f64 = 3.0; // 初めの温度（推定勝率のポイント）
const COOL: f64 = 0.9998; // 1回変えてみるごとに温度に掛ける値。STEPS 回で0.02ポイントまで下がる

/// プールのカード1枚の、探索に使う値。
struct Slot {
    card: Card,
    points: f64,
    /// 色の組（Model::colors の並び）ごとの、点数の補正。
    own: Vec<f64>,
    /// 要る色マナの記号の色と、色源の数ごとの、その色マナがそろう見込み。
    needs: Vec<(u8, Vec<f64>)>,
    mana: f64,
    turn: f64,
    /// クリーチャー、2マナ以下、5マナ以上、色ごとの、その色のマナ（混成を除く）が要るカードか。
    counts: u64,
    /// テーマごとの、見返りか、素材か。
    themes: u64,
    /// 要る色マナの色（混成を除く）、出せる色、起動型能力のコストの色。
    colors: u8,
    sources: u8,
    uses: u8,
    /// 土地の名前の種類を数えるための、名前ごとに違うビット。
    name: u128,
}

impl Slot {
    fn new(card: Card, pool: &[Card]) -> Slot {
        let d = data();
        let (t, info) = (&d.traits[card as usize], &d.cards[card as usize]);
        let points = d.model.cards[card as usize];
        let own = d.model.colors.iter().map(|c| c.cards[card as usize]);
        let odds = |need: usize| {
            let short = |sources| d.short40(sources, d.draws[card as usize], need);
            (0..=DECK).map(|sources| 1.0 - short(sources)).collect()
        };
        let single = t.needs.iter().filter(|(key, _)| key.text.len() == 1);
        let colors = single.fold(0, |bits, (key, _)| bits | key.bits);
        let kinds = [info.creature, info.cmc <= 2.0, t.turn >= 5];
        let pairs = t.payoff.iter().zip(&t.member);
        Slot {
            card,
            points: points.unwrap_or(0.0),
            own: own.map(|p| points.and(p).unwrap_or(0.0)).collect(),
            needs: t.needs.iter().map(|(k, n)| (k.bits, odds(*n))).collect(),
            mana: info.cmc,
            turn: t.turn as f64,
            counts: pack(
                kinds
                    .into_iter()
                    .chain((0..5).map(|k| colors >> k & 1 != 0)),
            ),
            themes: pack(pairs.flat_map(|(&payoff, &member)| [payoff, member])),
            colors,
            sources: t.sources,
            uses: t.uses,
            name: 1 << pool.iter().position(|&c| c == card).unwrap(),
        }
    }
}

/// 有無を6ビットずつ並べた数。デッキのカードの分を足すと、それぞれの枚数が並ぶ。
fn pack(flags: impl Iterator<Item = bool>) -> u64 {
    let flags = flags.enumerate();
    flags.map(|(k, flag)| (flag as u64) << (6 * k)).sum()
}

/// pack の k 番目の枚数。
fn field(sum: u64, k: usize) -> f64 {
    (sum >> (6 * k) & 63) as f64
}

/// 範囲から外れた分。
fn outside(x: f64, (low, high): (f64, f64)) -> f64 {
    (low - x).max(0.0) + (x - high).max(0.0)
}

/// 途中のデッキ。order はプールの番号の並びで、呪文の前から spells 枚と、土地の前から lands 枚が入っている。
#[derive(Clone, Copy)]
struct Deck {
    order: [u8; POOL],
    spells: usize,
    lands: usize,
    basics: [usize; 5],
}

/// 探すプール。カードの番号は、呪文、土地の順に付ける。
struct Search {
    slots: Vec<Slot>,
    /// 呪文の数。
    spells: usize,
    /// 要る色マナの記号の色。
    keys: Vec<u8>,
    /// 主な色のビットごとの、色の組の番号（Model::colors の並び）。
    own: [usize; 32],
}

impl Search {
    fn new(cards: &[Card]) -> Search {
        let d = data();
        let land = |card: Card| d.traits[card as usize].land;
        let mut slots: Vec<Slot> = cards.iter().map(|&card| Slot::new(card, cards)).collect();
        slots.sort_by(|a, b| {
            let order = land(a.card).cmp(&land(b.card));
            order.then(b.points.total_cmp(&a.points))
        });
        let mut keys: Vec<u8> = slots
            .iter()
            .flat_map(|s| s.needs.iter().map(|&(key, _)| key))
            .collect();
        keys.sort_unstable();
        keys.dedup();
        let model = |name: &str| d.model.colors.iter().position(|c| c.name == name);
        let own = std::array::from_fn(|bits| {
            let colors = winrate::COLORS.chars().enumerate();
            let main = colors.filter(|(k, _)| bits >> k & 1 != 0);
            let name: String = main.map(|(_, color)| color).collect();
            model(&name).or(model("他")).unwrap()
        });
        Search {
            spells: slots.iter().filter(|s| !land(s.card)).count(),
            slots,
            keys,
            own,
        }
    }

    /// デッキの推定勝率と、条件から外れた枚数。allowed（色のビット）の外の色が要る呪文も、外れたものとして数える。
    fn value(&self, deck: &Deck, allowed: u8) -> (f64, f64) {
        let m = &data().model;
        let slot = |&i: &u8| &self.slots[i as usize];
        let spells = || deck.order[..deck.spells].iter().map(slot);
        let lands = || deck.order[self.spells..][..deck.lands].iter().map(slot);
        let mut sources = [0; 32];
        for &key in &self.keys {
            let basics = (0..5).filter(|k| key >> k & 1 != 0).map(|k| deck.basics[k]);
            let others = lands().filter(|s| s.sources & key != 0).count();
            sources[key as usize] = basics.sum::<usize>() + others;
        }
        let (mut points, mut mana, mut turn, mut stuck, mut off) = (0.0, 0.0, 0.0, 0.0, 0.0);
        let (mut counts, mut themes, mut colors, mut names) = (0, 0, 0, 0);
        for s in spells() {
            let odds = s
                .needs
                .iter()
                .map(|(key, odds)| odds[sources[*key as usize]]);
            let castable: f64 = odds.product();
            stuck += 1.0 - castable;
            off += (CASTABLE - castable).max(0.0) + (s.colors & !allowed != 0) as u8 as f64;
            points += s.points;
            mana += s.mana;
            turn += s.turn;
            counts += s.counts;
            themes += s.themes;
            colors |= s.colors;
        }
        let main = (0..5).filter(|&k| field(counts, 3 + k) >= 4.0);
        let bits = main.clone().fold(0, |bits, k| bits | 1 << k);
        for s in lands() {
            // 起動型能力の色が主な色にない土地と、色マナを出すのにデッキの色を出さない土地は使わない（search と同じ）。
            let usable = s.uses & !(bits as u8) == 0 && (s.sources == 0 || s.sources & colors != 0);
            off += !usable as u8 as f64;
            points += s.points;
            themes += s.themes;
            names |= s.name;
        }
        let own = self.own[bits];
        points += spells().chain(lands()).map(|s| s.own[own]).sum::<f64>();
        let own = &m.colors[own];
        let size = deck.spells as f64;
        let more = (DECK - deck.spells) as f64 - 17.0;
        let by_land = |p: &[f64; 4]| {
            p[0] + p[1] * more + p[2] * more * more + p[3] * more * (turn / size - 3.0)
        };
        let mains = bits.count_ones() as f64;
        let slope = main.map(|k| m.heavy[k]).sum::<f64>() / mains.max(1.0);
        let [creatures, cheap, heavy] = [0, 1, 2].map(|k| field(counts, k));
        let mut win = m.average + points - m.deck_mean - own.mean
            + own.points
            + m.stuck_points * (stuck - by_land(&m.stuck_usual))
            + m.third.points * ((colors.count_ones() >= 3) as u8 as f64 - m.third.mean)
            + by_land(&m.lands)
            + slope * (heavy.clamp(1.0, 8.0) - own.heavy);
        off += outside(creatures, CREATURES)
            + outside(cheap, CHEAP)
            + outside(heavy, HEAVY)
            + outside(mana / size, AVERAGE) * size
            + (MAIN - mains).max(0.0);
        for (k, (theme, limits)) in m.themes.iter().zip(&THEME_LIMITS).enumerate() {
            let payoffs = field(themes, 2 * k);
            if payoffs == 0.0 {
                continue;
            }
            let members = if k == NAMED {
                let basics = deck.basics.iter().filter(|&&n| n > 0).count();
                names.count_ones() as f64 + basics as f64
            } else {
                field(themes, 2 * k + 1)
            };
            win += theme.points * payoffs * (members - theme.mean);
            off += (payoffs - limits.0).max(0.0) + (members - limits.1).max(0.0);
        }
        (win, off)
    }

    /// デッキを無作為に1か所変える。変えられないこともある。
    fn change(&self, deck: &mut Deck, rng: &mut PyRandom) {
        let (from, to) = (rng.below(5), rng.below(5));
        let (rest, extra) = (self.spells - deck.spells, self.slots.len() - self.spells);
        match rng.below(16) {
            // 呪文を入れ替える。ときどき、加えた呪文の色に基本土地も1枚替える。
            kind @ 0..10 => {
                let at = rng.below(deck.spells);
                deck.order.swap(at, deck.spells + rng.below(rest));
                let needs = &self.slots[deck.order[at] as usize].needs;
                let color = |k: &usize| needs.iter().any(|(key, _)| key >> k & 1 != 0);
                let to = (0..5).map(|k| (to + k) % 5).find(color);
                deck.recolor(from, to.filter(|_| kind < 3).unwrap_or(from));
            }
            10..12 => deck.recolor(from, to),
            // 基本土地と、ほかの土地を入れ替える。
            12..15 if extra > 0 => {
                let (at, end) = (self.spells + rng.below(extra), self.spells + deck.lands);
                if at < end {
                    deck.order.swap(at, end - 1);
                    deck.lands -= 1;
                    deck.basics[from] += 1;
                } else if deck.basics[from] > 0 {
                    deck.order.swap(at, end);
                    deck.lands += 1;
                    deck.basics[from] -= 1;
                }
            }
            // 土地の枚数を変える。
            15 if deck.spells > SPELLS.0 => {
                deck.order.swap(rng.below(deck.spells), deck.spells - 1);
                deck.spells -= 1;
                deck.basics[from] += 1;
            }
            15 if deck.basics[from] > 0 => {
                deck.order.swap(deck.spells, deck.spells + rng.below(rest));
                deck.spells += 1;
                deck.basics[from] -= 1;
            }
            _ => {}
        }
    }

    /// デッキのカードID（基本土地を含む40枚）。
    fn ids(&self, deck: &Deck) -> Vec<Card> {
        let lands = &deck.order[self.spells..][..deck.lands];
        let cards = deck.order[..deck.spells].iter().chain(lands);
        let basics = data().basic.iter().zip(deck.basics);
        cards
            .map(|&i| self.slots[i as usize].card)
            .chain(basics.flat_map(|(&card, n)| std::iter::repeat_n(card, n)))
            .collect()
    }
}

impl Deck {
    /// 基本土地1枚の色を変える。
    fn recolor(&mut self, from: usize, to: usize) {
        if self.basics[from] > 0 {
            self.basics[from] -= 1;
            self.basics[to] += 1;
        }
    }
}

/// プールのカード cards（基本土地を除く）で組める最高デッキ（基本土地を含む40枚のカードID）と推定勝率。
pub fn solve(cards: &[Card]) -> Result<(Vec<Card>, f64), String> {
    let search = Search::new(cards);
    if search.slots.len() > POOL || search.spells <= SPELLS.1 {
        return Err(format!(
            "プールは、土地以外のカードが{}枚以上、合わせて{POOL}枚までにしてください",
            SPELLS.1 + 1
        ));
    }
    let start = Deck {
        order: std::array::from_fn(|i| i as u8), // 点数の高い呪文から
        spells: SPELLS.0,
        lands: 0,
        basics: [4, 4, 3, 3, 3],
    };
    let mut rng = PyRandom::new(0);
    let mut best = (f64::NEG_INFINITY, None);
    // 3色以上の色が要るデッキには共通の差（Model::third）があるので、ちょうど2色のデッキは、何色でも使ってよい
    // 焼きなましでは見落としやすい。
    let pairs = (0..5).flat_map(|a| (a + 1..5).map(move |b| 1 << a | 1 << b));
    for allowed in std::iter::repeat_n(0b11111, ROUNDS).chain(pairs) {
        let (mut deck, mut now, mut heat) = (start, f64::NEG_INFINITY, HOT);
        for _ in 0..STEPS {
            heat *= COOL;
            let mut next = deck;
            search.change(&mut next, &mut rng);
            let (win, off) = search.value(&next, allowed);
            let key = win - PENALTY * off;
            if key >= now || rng.random() < ((key - now) / heat).exp() {
                (deck, now) = (next, key);
                if off == 0.0 && win > best.0 + 1e-9 {
                    best = (win, Some(deck));
                }
            }
        }
    }
    let (win, Some(deck)) = best else {
        return Err("プールのカードでは、条件に合うデッキを組めません".to_string());
    };
    let ids = search.ids(&deck);
    if (winrate::evaluate(&ids).winrate - win).abs() > 1e-9 {
        return Err("推定勝率が deck_winrate と一致しません".to_string());
    }
    Ok((ids, win))
}

/// プールの最高デッキの表示（推定勝率の内訳と、17Lands の利用者のデッキとの差）。
pub fn show(number: usize) -> Result<String, String> {
    let p = pool(number)?;
    let (deck, win) = solve(&p.cards)?;
    let player = winrate::evaluate(&p.deck).winrate;
    Ok(format!(
        "プール {number}（シールド {}）の最高デッキ: {}\n{}\n\n17Lands の利用者のデッキ（{}勝{}敗）: 推定勝率 {player:.1}%（最高デッキとの差 {:+.1}）",
        p.draft_id,
        outline(&deck),
        winrate::report(&deck),
        p.wins,
        p.losses,
        player - win
    ))
}

/// CSV の1行: pool, draft_id, colors, lands, winrate, cards（デッキのカードIDの昇順）, player（利用者のデッキの推定勝率）。
pub fn row(number: usize) -> Result<String, String> {
    let p = pool(number)?;
    let (deck, win) = solve(&p.cards)?;
    let player = winrate::evaluate(&p.deck).winrate;
    let columns = columns(&deck, win);
    Ok(format!("{number},{},{columns},{player:.2}", p.draft_id))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 最高デッキは、プールのカードと基本土地だけの40枚で、利用者のデッキより推定勝率が高い。
    #[test]
    fn builds_from_the_pool() {
        let p = pool(0).unwrap();
        let (deck, win) = solve(&p.cards).unwrap();
        assert_eq!(deck.len(), DECK);
        assert!(win > winrate::evaluate(&p.deck).winrate);
        let mut rest = p.cards;
        for card in deck.iter().filter(|c| !data().basic.contains(c)) {
            let at = rest.iter().position(|c| c == card);
            rest.swap_remove(at.expect("プールにないカード"));
        }
    }
}
