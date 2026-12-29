//! 最高デッキ: 17Lands の実際のドラフトの卓で、席0（17Lands の利用者）が取れたカードから組める最も推定勝率の高いデッキを探す。
//!
//! scripts/best_deck.py の Rust 版。データ（data/trk）は実行ファイルに埋め込む。同じ卓・同じ取ったカードに対して、
//! Python 版と同じデッキと推定勝率を出す。使い方は docs/best_deck.md と docs/draft.md を参照。
//!
//! pick は、この環境で作ったピック（先読み）。Python 版はない。使い方は docs/pick.md を参照。

pub mod cli;
pub mod data;
pub mod draft;
mod json;
pub mod pick;
pub mod pyrandom;
pub mod sealed;
pub mod search;
pub mod winrate;

pub use data::{Card, PACK_SIZE, TURNS, Table};
use draft::{SEATS, Visit};
use search::{Choice, Search, State};

/// 卓の最高デッキと、その計画どおりのピック。
pub struct Best {
    pub table: Table,
    pub win: f64,
    /// 基本土地を含む40枚のカードID。
    pub deck: Vec<Card>,
    /// 席0が取ったカード（手番順）。計画のない手番では17Lands の利用者と同じカードを取り、パックになければ
    /// ID が最も小さいカードを取る。パックが空の手番は None。
    pub picks: Vec<Option<Card>>,
    /// 手番ごとの、デッキに入れるカードを取る計画か。
    pub planned: Vec<bool>,
}

/// 訪問ごとに、初回と8手後に取るカード。
fn plan(seen: &[Visit], s: &Search, state: &State) -> Vec<Vec<Card>> {
    seen.iter()
        .zip(&state.pick)
        .enumerate()
        .map(|(v, (visit, &j))| match s.options[v][j].cards() {
            &[a, b] if !visit.has_pair(a, b) => vec![b, a],
            cards => cards.to_vec(),
        })
        .collect()
}

/// 手番ごとのカード。カードのない手番は None。
type Steps = Vec<Option<Card>>;

/// 計画どおりに席0が取ったときの、手番ごとのピックと計画したカード。
fn replay(table: &Table, seen: &[Visit], plans: &[Vec<Card>]) -> Result<(Steps, Steps), String> {
    let mut want = vec![None; TURNS];
    for (visit, cards) in seen.iter().zip(plans) {
        for (k, &card) in cards.iter().enumerate() {
            want[visit.step + k * SEATS] = Some(card);
        }
    }
    let mut missing = None;
    let position = |pack: &[Card], card: Card| pack.iter().position(|&c| c == card);
    let picks = draft::draft(table, |step, pack| match want[step] {
        Some(card) => position(pack, card).unwrap_or_else(|| {
            missing.get_or_insert(step);
            0
        }),
        None => position(pack, table.picks[step]).unwrap_or_else(|| {
            let lowest = pack.iter().min().unwrap();
            position(pack, *lowest).unwrap()
        }),
    });
    match missing {
        Some(step) => Err(format!("手番 {step} に計画したカードがパックにありません")),
        None => Ok((picks, want)),
    }
}

/// 卓の最高デッキを探し、計画どおりにピックできることと、deck_winrate の推定勝率と一致することを確かめる。
pub fn solve(table: Table) -> Result<Best, String> {
    let seen = draft::visits(&table);
    let (s, state) = search::search(&search::choices(&seen), table.number as i64)?;
    let (picks, want) = replay(&table, &seen, &plan(&seen, &s, &state))?;
    let deck = s.mode.ids(&state.cards, state.split);
    let mut planned: Vec<Card> = want.iter().flatten().copied().collect();
    let mut cards = state.cards.clone();
    planned.sort_unstable();
    cards.sort_unstable();
    let checks = [
        ("計画したカードがデッキと一致しません", planned == cards),
        ("条件に合うデッキがありません", state.off == 0.0),
        (
            "主な色が違います",
            winrate::main_colors(&deck) == s.mode.colors,
        ),
        (
            "推定勝率が deck_winrate と一致しません",
            (winrate::evaluate(&deck).winrate - state.win).abs() < 1e-9,
        ),
    ];
    if let Some((message, _)) = checks.iter().find(|(_, ok)| !ok) {
        return Err(format!("卓 {}: {message}", table.number));
    }
    Ok(Best {
        table,
        win: state.win,
        deck,
        picks,
        planned: want.iter().map(Option::is_some).collect(),
    })
}

/// 取ったカードだけで組める最高デッキ（基本土地を含む40枚のカードID）と推定勝率。条件と探し方は卓の最高デッキと同じ。
///
/// ほかの取り方と最高デッキを比べるのに使う。条件に合うデッキを組めなければエラー。
pub fn pool_deck(picks: &[Card]) -> Result<(Vec<Card>, f64), String> {
    let count = data::data().cards.len();
    if let Some(card) = picks.iter().find(|&&c| c as usize >= count) {
        return Err(format!("カードID {card} はありません"));
    }
    let options: Vec<Vec<Choice>> = picks
        .iter()
        .map(|&c| vec![Choice::NONE, Choice::one(c)])
        .collect();
    let (s, state) = search::search(&options, 0)?;
    if state.off != 0.0 {
        return Err("取ったカードでは、条件に合うデッキを組めません".to_string());
    }
    Ok((s.mode.ids(&state.cards, state.split), state.win))
}

/// デッキの色、土地の枚数、基本土地の内訳の表示。
fn outline(deck: &[Card]) -> String {
    let d = data::data();
    let (main, used) = (winrate::main_colors(deck), winrate::colors(deck, 1));
    let name = |c| ["白", "青", "黒", "赤", "緑"][winrate::COLORS.find(c).unwrap()];
    let mut colors: String = main.chars().map(name).collect();
    if used.len() > main.len() {
        let touch = used.chars().filter(|&c| !main.contains(c)).map(name);
        colors.extend(std::iter::once("タッチ").chain(touch));
    }
    let basics: Vec<String> = winrate::counter(deck)
        .into_iter()
        .filter(|(c, _)| d.basic.contains(c))
        .map(|(c, n)| format!("{} {n}枚", d.cards[c as usize].japanese))
        .collect();
    format!(
        "{colors}・土地{}枚（基本土地 {}）",
        lands(deck),
        basics.join("・")
    )
}

fn lands(deck: &[Card]) -> usize {
    let traits = &data::data().traits;
    deck.iter().filter(|&&c| traits[c as usize].land).count()
}

/// 手番ごとのピックの表示。used はデッキに入れるカードを取った手番か、note は利用者のカードに添える言葉。
fn list(
    table: &Table,
    picks: &[Option<Card>],
    used: &[bool],
    note: impl Fn(usize) -> String,
) -> Vec<String> {
    let japanese = |card: Card| data::data().cards[card as usize].japanese.as_str();
    let line = |(step, &card): (usize, &Option<Card>)| {
        let human = table.picks[step];
        format!(
            "{}-{:<2} {} {}{}",
            step / PACK_SIZE + 1,
            step % PACK_SIZE + 1,
            if used[step] { '*' } else { ' ' },
            card.map_or("（取れるカードなし）", japanese),
            if card == Some(human) {
                String::new()
            } else {
                format!("（{}{}）", japanese(human), note(step))
            }
        )
    };
    picks.iter().enumerate().map(line).collect()
}

/// 卓の最高デッキの表示（推定勝率の内訳とピック）。
pub fn show(number: usize) -> Result<String, String> {
    let best = solve(data::table(number)?)?;
    let mut lines = vec![
        format!(
            "卓 {number}（ドラフト {}）の最高デッキ: {}",
            best.table.draft_id,
            outline(&best.deck)
        ),
        winrate::report(&best.deck),
        String::new(),
        "ピック（* はデッキに入れるカード。括弧は、17Lands の利用者が違うカードを取った手番の、利用者のカード）"
            .to_string(),
    ];
    lines.extend(list(&best.table, &best.picks, &best.planned, |_| {
        String::new()
    }));
    Ok(lines.join("\n"))
}

/// デッキの CSV の欄: colors, lands, winrate, cards（デッキのカードIDの昇順）。
fn columns(deck: &[Card], win: f64) -> String {
    let mut ids = deck.to_vec();
    ids.sort_unstable();
    let ids: Vec<String> = ids.iter().map(Card::to_string).collect();
    let colors = winrate::main_colors(deck);
    format!("{colors},{},{win:.2},{}", lands(deck), ids.join(" "))
}

/// CSV の1行: table, draft_id, colors, lands, winrate, cards（デッキのカードIDの昇順）。
pub fn row(number: usize) -> Result<String, String> {
    let best = solve(data::table(number)?)?;
    Ok(format!(
        "{number},{},{}",
        best.table.draft_id,
        columns(&best.deck, best.win)
    ))
}
