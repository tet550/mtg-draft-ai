//! 最高デッキ: 他の7席が実測の取得率どおりにピックする8人ドラフトで、席0が取れるカードから組める最も推定勝率の高いデッキを探す。
//!
//! scripts/best_deck.py の Rust 版。データ（data/trk）は実行ファイルに埋め込む。同じ卓・同じ取ったカードに対して、
//! Python 版と同じデッキと推定勝率を出す。使い方は docs/best_deck.md を参照。

mod csv;
pub mod data;
pub mod draft;
mod json;
pub mod pyrandom;
pub mod search;
pub mod winrate;

pub use data::{Card, PACK_SIZE, Pack};
use draft::{ROUNDS, SEATS, Visit};
use search::{Choice, Search, State};

/// 卓の最高デッキと、その計画どおりのピック。
pub struct Best {
    pub seed: i64,
    pub colors: &'static str,
    pub lands: usize,
    pub win: f64,
    /// 基本土地を含む40枚のカードID。
    pub deck: Vec<Card>,
    /// 席0が取ったカード（手番順）。計画のない手番では、他席と同じく取得率が最も高いカードを取る。
    pub picks: Vec<Card>,
    /// 手番ごとの、デッキに入れるカードを取る計画か。
    pub planned: Vec<bool>,
}

/// 訪問ごとに、初回と8手後に取るカード。
fn plan(table: &[Visit], s: &Search, state: &State) -> Vec<Vec<Card>> {
    table
        .iter()
        .zip(&state.pick)
        .enumerate()
        .map(|(v, (visit, &j))| match s.options[v][j].cards() {
            &[a, b] if !visit.has_pair(a, b) => vec![b, a],
            cards => cards.to_vec(),
        })
        .collect()
}

/// 計画どおりに席0が取ったときの、手番ごとのピックと計画したカード。
fn replay(
    opened: &[Pack],
    table: &[Visit],
    plans: &[Vec<Card>],
) -> Result<(Vec<Card>, Vec<Option<Card>>), String> {
    let mut want = vec![None; ROUNDS * PACK_SIZE];
    for (visit, cards) in table.iter().zip(plans) {
        for (k, &card) in cards.iter().enumerate() {
            want[visit.step + k * SEATS] = Some(card);
        }
    }
    let mut missing = None;
    let picks = draft::draft(opened, |step, pack| match want[step] {
        Some(card) => pack.iter().position(|&c| c == card).unwrap_or_else(|| {
            missing.get_or_insert(step);
            0
        }),
        None => draft::top_rate(pack, step % PACK_SIZE),
    });
    match missing {
        Some(step) => Err(format!("手番 {step} に計画したカードがパックにありません")),
        None => Ok((picks, want)),
    }
}

/// 卓の最高デッキを探し、計画どおりにピックできることと、deck_winrate の推定勝率と一致することを確かめる。
pub fn solve(seed: i64) -> Result<Best, String> {
    let opened = draft::open_packs(seed);
    let table = draft::visits(&opened);
    let (s, state) = search::search(&search::choices(&table), seed)?;
    let (picks, want) = replay(&opened, &table, &plan(&table, &s, &state))?;
    let deck = s.mode.ids(&state.cards, state.split);
    let mut planned: Vec<Card> = want.iter().flatten().copied().collect();
    let mut cards = state.cards.clone();
    planned.sort_unstable();
    cards.sort_unstable();
    let checks = [
        ("計画したカードがデッキと一致しません", planned == cards),
        ("構成の範囲に入るデッキがありません", state.off == 0.0),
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
        return Err(format!("卓 {seed}: {message}"));
    }
    Ok(Best {
        seed,
        colors: s.mode.colors,
        lands: s.mode.lands,
        win: state.win,
        deck,
        picks,
        planned: want.iter().map(Option::is_some).collect(),
    })
}

/// 取ったカードだけで組める最高デッキ（基本土地を含む40枚のカードID）と推定勝率。条件と探し方は卓の最高デッキと同じ。
///
/// ほかの取り方と最高デッキを比べるのに使う。主な色が1〜2色の40枚のデッキか、構成の範囲に入るデッキを組めなければエラー。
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
        return Err("取ったカードでは、構成の範囲に入るデッキを組めません".to_string());
    }
    Ok((s.mode.ids(&state.cards, state.split), state.win))
}

/// 卓の最高デッキの表示（推定勝率の内訳とピック）。
pub fn show(seed: i64) -> Result<String, String> {
    let best = solve(seed)?;
    let d = data::data();
    let names: String = best
        .colors
        .chars()
        .map(|c| ["白", "青", "黒", "赤", "緑"][winrate::COLORS.find(c).unwrap()])
        .collect();
    let basics: Vec<String> = winrate::counter(&best.deck)
        .into_iter()
        .filter(|(c, _)| d.basic.contains(c))
        .map(|(c, n)| format!("{} {n}枚", d.cards[c as usize].japanese))
        .collect();
    let mut lines = vec![
        format!(
            "卓 {seed} の最高デッキ: {names}・土地{}枚（基本土地 {}）",
            best.lands,
            basics.join("・")
        ),
        winrate::report(&best.deck),
        String::new(),
        "ピック（* はデッキに入れるカード）".to_string(),
    ];
    for (step, &card) in best.picks.iter().enumerate() {
        let mark = if best.planned[step] { '*' } else { ' ' };
        lines.push(format!(
            "{}-{:<2} {mark} {}",
            step / PACK_SIZE + 1,
            step % PACK_SIZE + 1,
            d.cards[card as usize].japanese
        ));
    }
    Ok(lines.join("\n"))
}

/// CSV の1行: seed, colors, lands, winrate, cards（デッキのカードIDの昇順）。
pub fn row(seed: i64) -> Result<String, String> {
    let best = solve(seed)?;
    let mut deck = best.deck;
    deck.sort_unstable();
    let cards: Vec<String> = deck.iter().map(Card::to_string).collect();
    Ok(format!(
        "{seed},{},{},{:.2},{}",
        best.colors,
        best.lands,
        best.win,
        cards.join(" ")
    ))
}
