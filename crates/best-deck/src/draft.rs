//! 卓での席0のドラフト（best_deck.py の wheel・draft・Visit・visits）。

use crate::data::{Card, PACK_SIZE, ROUNDS, TURNS, Table};

pub const SEATS: usize = 8;
const FIRST: usize = SEATS; // ラウンドごとに、初めて見るパックの数
pub const WHEEL: usize = PACK_SIZE - SEATS; // ラウンドの1〜6手目に見るパックは、8手後にもう一度回ってくる

/// 席0が手番 step（各ラウンドの1〜6手目）に card を取ったとき、8手後に回ってくるパック。
///
/// 実測の8手後のパックから card を1枚除く。17Lands の利用者と同じカードを取ったときは実測のまま。
/// 利用者が取ったカードは他席の誰かが代わりに取り、他席のほかのピックは変わらないものとみなす。
pub fn wheel(table: &Table, step: usize, card: Card) -> Vec<Card> {
    let mut rest = table.packs[step + SEATS].clone();
    if card != table.picks[step]
        && let Some(i) = rest.iter().position(|&c| c == card)
    {
        rest.remove(i);
    }
    rest
}

/// 卓で席0が picks まで取ったあとに見るパック。
///
/// 各ラウンドの1〜8手目は実測のパック、9〜14手目は8手前に取ったカードによる wheel のパック。8手前に取ったカードが
/// 分からなければ（None）、実測のまま。
pub fn offer(table: &Table, picks: &[Option<Card>]) -> Vec<Card> {
    let step = picks.len();
    let first = (step % PACK_SIZE >= FIRST).then(|| picks[step - SEATS]);
    match first.flatten() {
        Some(card) => wheel(table, step - SEATS, card),
        None => table.packs[step].clone(),
    }
}

/// 卓で席0が choose(手番, パック) の位置のカードを取ったときの、手番ごとのピック。
///
/// パックが空の手番（6手目に、14手目に戻ってくるはずの1枚を取ったときの14手目）のピックは None。
pub fn draft(table: &Table, choose: impl FnMut(usize, &[Card]) -> usize) -> Vec<Option<Card>> {
    resume(table, Vec::with_capacity(TURNS), choose)
}

/// picks まで取ったあとを、卓 table のパックから draft と同じように最後まで取る。
pub fn resume(
    table: &Table,
    mut picks: Vec<Option<Card>>,
    mut choose: impl FnMut(usize, &[Card]) -> usize,
) -> Vec<Option<Card>> {
    for step in picks.len()..TURNS {
        let pack = offer(table, &picks);
        picks.push((!pack.is_empty()).then(|| pack[choose(step, &pack)]));
    }
    picks
}

/// 各ラウンドの1〜8手目に席0が初めて見るパックと、取れる（初回, 8手後）の組。
pub struct Visit {
    pub step: usize,
    pub pack: Vec<Card>,
    /// 昇順で重複なし。
    pub pairs: Vec<(Card, Card)>,
}

impl Visit {
    fn new(table: &Table, step: usize) -> Visit {
        let pack = table.packs[step].clone();
        let mut pairs = Vec::new();
        if step % PACK_SIZE < WHEEL {
            for &a in &pack {
                pairs.extend(wheel(table, step, a).into_iter().map(|b| (a, b)));
            }
        }
        pairs.sort_unstable();
        pairs.dedup();
        Visit { step, pack, pairs }
    }

    /// 初回に a、8手後に b を取れるか。
    pub fn has_pair(&self, a: Card, b: Card) -> bool {
        self.pairs.binary_search(&(a, b)).is_ok()
    }
}

/// 席0が初めて見る24パック。
pub fn visits(table: &Table) -> Vec<Visit> {
    (0..ROUNDS)
        .flat_map(|r| (0..FIRST).map(move |k| r * PACK_SIZE + k))
        .map(|step| Visit::new(table, step))
        .collect()
}
