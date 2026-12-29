//! サイト（web/）の計算。best-deck を WebAssembly にして、ブラウザの中で動かす。使い方は docs/web.md を参照。
//!
//! 命令は「名前 整数 整数 …」、答えは JSON の文字列でやり取りする（web/engine.js）。失敗したときの答えは
//! `{"error": "説明"}`。取れるカードがない手番のピックは -1 で表す。
//!
//! 「卓」は、番号か、サイトに入っていないドラフトそのもの（MTG Arena との同期で使う）。ドラフトは
//! 「-1 手番の数 ピック… パック…」で表し、パックは、次に取る手番の分まで、それぞれ「枚数 カード…」と並べる。
//! 記録のないピックは -1、記録のないパックは0枚にする。
//!
//! | 命令 | 答え |
//! |---|---|
//! | `tables` | 卓の数 |
//! | `average` | 全試合の平均勝率（%） |
//! | `pack 卓 ピック…` | 今の手番のパックのカードID |
//! | `picks 卓` | 17Lands の利用者のピック42枚 |
//! | `outlook 卓 ピック…` | 今のパックの候補ごとの [カードID, 見込み, 最もよい候補との差]。よい順 |
//! | `human 卓` | 17Lands の利用者のカードで組める最も推定勝率の高いデッキの `deck` と `win`（組めなければ null） |
//! | `best 卓` | 最高デッキの `deck` と `win`、手番ごとの、デッキに入れるために取るカード `picks`（ない手番は -1） |
//! | `deck カード…` | 取ったカードで組める最も推定勝率の高いデッキの `deck` と `win`（組めなければ null） |
//! | `lands 枚数 カード…` | 基本土地の色ごとの枚数（白、青、黒、赤、緑の順） |
//! | `score カード…` | 40枚以上のデッキの推定勝率 `win`、平均勝率に足す内訳 `parts`、カードの点数 `points` |
//! | `pools` | シールドのプールの数 |
//! | `pool プール` | プールのカードID（基本土地を除く） |
//! | `pool-human プール` | 17Lands の利用者が初めに使ったデッキの `deck` と `win`、勝った試合と負けた試合の数 `wins` と `losses` |
//! | `pool-best プール` | プールのカードで組める最高デッキの `deck` と `win`（組めなければ null） |

use best_deck::data::{Card, DECK, LARGEST, TURNS, Table, data, pool, pools, table, tables};
use best_deck::pick::{Picker, SAMPLES};
use best_deck::{draft, pool_deck, sealed, solve, winrate};
use std::cell::RefCell;

thread_local! {
    static INPUT: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    static OUTPUT: RefCell<String> = const { RefCell::new(String::new()) };
}

/// 命令（UTF-8、len バイト）を書き込む場所を用意する。
#[unsafe(no_mangle)]
pub extern "C" fn input(len: usize) -> *mut u8 {
    INPUT.with_borrow_mut(|bytes| {
        bytes.clear();
        bytes.resize(len, 0);
        bytes.as_mut_ptr()
    })
}

/// input に書き込んだ命令を実行し、答えの長さ（バイト）を返す。
#[unsafe(no_mangle)]
pub extern "C" fn run() -> usize {
    let text = INPUT.with_borrow(|bytes| String::from_utf8_lossy(bytes).into_owned());
    let out = answer(&text).unwrap_or_else(|e| format!("{{\"error\":{}}}", quote(&e)));
    OUTPUT.with_borrow_mut(|slot| {
        *slot = out;
        slot.len()
    })
}

/// 答えの場所。
#[unsafe(no_mangle)]
pub extern "C" fn output() -> *const u8 {
    OUTPUT.with_borrow(|text| text.as_ptr())
}

fn answer(text: &str) -> Result<String, String> {
    let mut words = text.split_whitespace();
    let name = words.next().unwrap_or_default();
    let values = words
        .map(|w| w.parse().map_err(|_| format!("整数ではありません: {w}")))
        .collect::<Result<Vec<i64>, String>>()?;
    match name {
        "tables" => Ok(tables().to_string()),
        "average" => Ok(data().model.average.to_string()),
        "pack" => {
            let (t, picks) = place(&values)?;
            Ok(list(&seen(&t, picks)?[picks.len()]))
        }
        "picks" => Ok(list(&place(&values)?.0.picks)),
        "outlook" => {
            let (t, picks) = place(&values)?;
            outlook(&t, picks)
        }
        "human" => Ok(built(&place(&values)?.0.picks)),
        "best" => {
            let (t, _) = place(&values)?;
            if t.picks.len() < TURNS || t.packs.iter().any(Vec::is_empty) {
                return Err("パックの記録がそろっていません".to_string());
            }
            let best = solve(t)?;
            let picks: Vec<i64> = best
                .picks
                .iter()
                .zip(&best.planned)
                .map(|(card, &planned)| card.filter(|_| planned).map_or(-1, i64::from))
                .collect();
            Ok(format!(
                "{{\"deck\":{},\"win\":{:.4},\"picks\":{}}}",
                list(&best.deck),
                best.win,
                list(&picks)
            ))
        }
        "deck" => Ok(built(&cards(&values)?)),
        "lands" => {
            let (n, rest) = first(&values)?;
            if n > DECK {
                return Err(format!("基本土地は{DECK}枚までです"));
            }
            Ok(list(&lands(&cards(rest)?, n)))
        }
        "score" => score(&cards(&values)?),
        "pools" => Ok(pools().to_string()),
        "pool" => Ok(list(&pool(first(&values)?.0)?.cards)),
        "pool-human" => {
            let p = pool(first(&values)?.0)?;
            Ok(format!(
                "{{\"deck\":{},\"win\":{:.4},\"wins\":{},\"losses\":{}}}",
                list(&p.deck),
                winrate::evaluate(&p.deck).winrate,
                p.wins,
                p.losses
            ))
        }
        "pool-best" => Ok(result(sealed::solve(&pool(first(&values)?.0)?.cards).ok())),
        _ => Err(format!("不明な命令です: {name}")),
    }
}

/// 初めの整数（0以上）と、残り。
fn first(values: &[i64]) -> Result<(usize, &[i64]), String> {
    let (&n, rest) = values.split_first().ok_or("整数が足りません")?;
    let n = usize::try_from(n).map_err(|_| "0以上の整数を渡してください")?;
    Ok((n, rest))
}

/// 初めの「卓」と、残り。
fn place(values: &[i64]) -> Result<(Table, &[i64]), String> {
    let Some((-1, rest)) = values.split_first() else {
        let (n, rest) = first(values)?;
        return Ok((table(n)?, rest));
    };
    let (turns, rest) = first(rest)?;
    if turns > TURNS {
        return Err(format!("ピックは{TURNS}手までです"));
    }
    let (picks, mut rest) = rest.split_at_checked(turns).ok_or("整数が足りません")?;
    let mut packs = Vec::new();
    for step in 0..TURNS.min(turns + 1) {
        let (n, after) = first(rest)?;
        let (pack, after) = after.split_at_checked(n).ok_or("整数が足りません")?;
        // 取ったカードがパックになければ、どちらかの記録が欠けているので、パックの記録もないものとして扱う
        let known = picks.get(step).is_none_or(|card| pack.contains(card));
        packs.push(cards(if known { pack } else { &[] })?);
        rest = after;
    }
    let picks = picks.iter().map(|&n| Ok(pick(n)?.unwrap_or(Card::MAX)));
    let table = Table {
        number: tables(), // サイトの卓の、どの番号とも重ならない
        draft_id: "",
        picks: picks.collect::<Result<_, String>>()?,
        packs,
    };
    Ok((table, rest))
}

/// 1手のピック。-1 は None。
fn pick(n: i64) -> Result<Option<Card>, String> {
    match n {
        -1 => Ok(None),
        n => Ok(cards(&[n])?.pop()),
    }
}

fn cards(values: &[i64]) -> Result<Vec<Card>, String> {
    let known = |&n: &i64| {
        Card::try_from(n)
            .ok()
            .filter(|&c| (c as usize) < data().cards.len())
    };
    values
        .iter()
        .map(|n| known(n).ok_or(format!("カードID {n} はありません")))
        .collect()
}

/// 卓 t で picks のとおりに取るときに見るパック。初めの手番から、picks の次の手番まで。
fn seen(t: &Table, picks: &[i64]) -> Result<Vec<Vec<Card>>, String> {
    if picks.len() >= t.packs.len() {
        return Err(format!("ピックは{}手までです", t.packs.len() - 1));
    }
    let mut packs = Vec::new();
    let mut taken = Vec::new();
    for (step, &n) in picks.iter().enumerate() {
        let (pack, card) = (draft::offer(t, &taken), pick(n)?);
        let fits = card.map_or(pack.is_empty(), |c| pack.contains(&c));
        if !fits && !t.packs[step].is_empty() {
            return Err(format!("{}手目に取れないカードです", step + 1));
        }
        packs.push(pack);
        taken.push(card);
    }
    packs.push(draft::offer(t, &taken));
    Ok(packs)
}

/// 今のパックの候補ごとの見込み。どの候補も上限の回数まで試す。
fn outlook(t: &Table, picks: &[i64]) -> Result<String, String> {
    let packs = seen(t, picks)?;
    let mut picker = Picker::new(SAMPLES, Some(t.number));
    for (pack, &n) in packs.iter().zip(picks) {
        picker.take(pack, pick(n)?);
    }
    let pack = &packs[picks.len()];
    if pack.is_empty() {
        return Ok("[]".to_string());
    }
    let rows = picker
        .outlook(pack)
        .into_iter()
        .map(|o| format!("[{},{:.3},{:.3}]", o.card, o.win, o.behind));
    Ok(join(rows))
}

/// 取ったカードで組める最も推定勝率の高いデッキ。
fn built(pool: &[Card]) -> String {
    result(pool_deck(pool).ok())
}

fn result(deck: Option<(Vec<Card>, f64)>) -> String {
    match deck {
        Some((deck, win)) => format!("{{\"deck\":{},\"win\":{win:.4}}}", list(&deck)),
        None => "{\"deck\":null,\"win\":null}".to_string(),
    }
}

/// cards に足す基本土地 n 枚の内訳。推定勝率が上がらなくなるまで、1枚ずつ別の色に替える。
fn lands(cards: &[Card], n: usize) -> [usize; 5] {
    let d = data();
    let needs = cards.iter().flat_map(|&c| &d.traits[c as usize].needs);
    let bits = needs.fold(0, |bits, (key, _)| bits | key.bits);
    let colors: Vec<usize> = match (0..5).filter(|c| bits & 1 << c != 0).collect::<Vec<_>>() {
        none if none.is_empty() => vec![0],
        some => some,
    };
    let win = |split: &[usize; 5]| {
        let mut deck = cards.to_vec();
        for (&land, &count) in d.basic.iter().zip(split) {
            deck.extend(std::iter::repeat_n(land, count));
        }
        winrate::evaluate(&deck).winrate
    };
    let mut split = [0; 5];
    for k in 0..n {
        split[colors[k % colors.len()]] += 1;
    }
    if colors.len() == 1 || n == 0 {
        return split;
    }
    let mut best = win(&split);
    loop {
        let mut next = None;
        for &from in colors.iter().filter(|&&c| split[c] > 0) {
            for &to in colors.iter().filter(|&&c| c != from) {
                let mut moved = split;
                moved[from] -= 1;
                moved[to] += 1;
                let value = win(&moved);
                if value > best + 1e-9 {
                    (best, next) = (value, Some(moved));
                }
            }
        }
        match next {
            Some(moved) => split = moved,
            None => return split,
        }
    }
}

fn score(deck: &[Card]) -> Result<String, String> {
    if !(DECK..=LARGEST).contains(&deck.len()) {
        return Err(format!(
            "デッキは{DECK}枚から{LARGEST}枚までにしてください（今は{}枚）",
            deck.len()
        ));
    }
    let e = winrate::evaluate(deck);
    let parts = e.parts.iter().map(|p| {
        let name = quote(p.name);
        format!("{{\"name\":{name},\"points\":{:.4}}}", p.points)
    });
    let points = e.points.iter().map(|(c, p)| format!("[{c},{p:.4}]"));
    Ok(format!(
        "{{\"win\":{:.4},\"parts\":{},\"points\":{}}}",
        e.winrate,
        join(parts),
        join(points)
    ))
}

fn list(items: &[impl ToString]) -> String {
    join(items.iter().map(ToString::to_string))
}

fn join(items: impl Iterator<Item = String>) -> String {
    format!("[{}]", items.collect::<Vec<_>>().join(","))
}

/// JSON の文字列。
fn quote(text: &str) -> String {
    let mut out = String::from("\"");
    for c in text.chars() {
        match c {
            '"' | '\\' => out.extend(['\\', c]),
            c if c < ' ' => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 利用者のピックを手番ごとのパックでたどれ、組んだデッキを採点すると同じ推定勝率になる。
    #[test]
    fn follows_a_recorded_draft() {
        let mut command = "pack 3".to_string();
        let picks = answer("picks 3").unwrap();
        for card in picks.trim_matches(['[', ']']).split(',') {
            let pack = answer(&command).unwrap();
            let mut ids = pack.trim_matches(['[', ']']).split(',');
            assert!(ids.any(|id| id == card), "{command}: {card}");
            command += &format!(" {card}");
        }
        let built = answer("human 3").unwrap();
        let (deck, win) = built.split_once("],").unwrap();
        let deck = deck.trim_start_matches("{\"deck\":[").replace(',', " ");
        let win = win.trim_end_matches('}');
        let scored = answer(&format!("score {deck}")).unwrap();
        assert!(scored.starts_with(&format!("{{{win},")), "{win}: {scored}");
    }

    /// 番号の代わりにピックとパックを渡しても、同じ卓になる。途中までのものと、記録の欠けたものも渡せる。
    #[test]
    fn takes_a_draft_outside_the_site() {
        let t = table(3).unwrap();
        let words = |cards: &[Card]| list(cards).replace(['[', ']'], "").replace(',', " ");
        let given = |picks: &str, packs: &[Vec<Card>]| {
            let turns = picks.split_whitespace().count();
            let packs = packs.iter().map(|p| format!("{} {}", p.len(), words(p)));
            format!("-1 {turns} {picks} {}", packs.collect::<Vec<_>>().join(" "))
        };
        let whole = given(&words(&t.picks), &t.packs);
        let win = |table: &str| {
            let best = answer(&format!("best {table}")).unwrap();
            best.split("\"picks\"").next().unwrap().to_string()
        };
        assert_eq!(win("3"), win(&whole));
        // 利用者と違うカードを取る
        let mut other = String::new();
        for _ in 0..TURNS - 1 {
            let pack = answer(&format!("pack 3 {other}")).unwrap();
            assert_eq!(pack, answer(&format!("pack {whole} {other}")).unwrap());
            let last = pack.trim_matches(['[', ']']).rsplit(',').next().unwrap();
            other += &format!(" {}", if last.is_empty() { "-1" } else { last });
        }
        // 3手目のパックと、5手目に取ったカードが分からないまま、12手目のパックを比べる
        let mut packs = t.packs[..12].to_vec();
        packs[2].clear();
        let mut picks: Vec<String> = t.picks[..11].iter().map(Card::to_string).collect();
        picks[4] = "-1".to_string();
        let picks = picks.join(" ");
        let rows = answer(&format!("outlook {} {picks}", given(&picks, &packs))).unwrap();
        assert!(rows.starts_with("[["), "{rows}");
        assert!(answer(&format!("best {}", given(&picks, &packs))).is_err());
    }
}
