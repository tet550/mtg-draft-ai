//! 8人ドラフトの進行（best_deck.py の open_packs・top_rate・draft・wheel・visits）。

use crate::data::{Card, PACK_SIZE, Pack, data, packs};
use crate::pyrandom::PyRandom;

pub const SEATS: usize = 8;
pub const ROUNDS: usize = 3;
const FIRST: usize = SEATS; // ラウンドごとに、初めて見るパックの数
const WHEEL: usize = PACK_SIZE - SEATS; // ラウンドの1〜6手目に見るパックは、8手後にもう一度回ってくる

/// 卓の24パック: 開封直後のパックから、seed を乱数の種にして復元抽出する。ラウンドごとに席0から順に8個。
pub fn open_packs(seed: i64) -> Vec<Pack> {
    let packs = packs();
    let mut rng = PyRandom::new(seed);
    (0..SEATS * ROUNDS)
        .map(|_| packs[rng.below(packs.len())])
        .collect()
}

/// 他席が取るカードの位置: その手番の取得率が最も高いカード。同じなら全体の取得率が高い方、次にIDが小さい方。
pub fn top_rate(pack: &[Card], turn: usize) -> usize {
    let rates = &data().rates;
    let key = |c: Card| {
        (
            rates[c as usize].by_turn[turn],
            rates[c as usize].overall,
            c,
        )
    };
    let mut best = 0;
    for i in 1..pack.len() {
        let (a, b) = (key(pack[i]), key(pack[best]));
        // Python のタプルの比較 (取得率, 全体の取得率, -ID) > と同じ。
        let greater = if a.0 != b.0 {
            a.0 > b.0
        } else if a.1 != b.1 {
            a.1 > b.1
        } else {
            a.2 < b.2
        };
        if greater {
            best = i;
        }
    }
    best
}

/// 8人ドラフトを進め、席0が取ったカードを手番順に返す。choose(手番, パック) は席0が取るカードの位置。
///
/// 手番は0〜41。1・3ラウンドは席番号が1つ大きい席へ、2ラウンドは小さい席へパックを渡す。
pub fn draft(opened: &[Pack], mut choose: impl FnMut(usize, &[Card]) -> usize) -> Vec<Card> {
    let mut picks = Vec::with_capacity(ROUNDS * PACK_SIZE);
    for r in 0..ROUNDS {
        let mut hands: Vec<Vec<Card>> =
            (0..SEATS).map(|s| opened[r * SEATS + s].to_vec()).collect();
        for turn in 0..PACK_SIZE {
            for (s, pack) in hands.iter_mut().enumerate() {
                let i = if s == 0 {
                    choose(r * PACK_SIZE + turn, pack)
                } else {
                    top_rate(pack, turn)
                };
                let card = pack.remove(i);
                if s == 0 {
                    picks.push(card);
                }
            }
            if r % 2 == 0 {
                hands.rotate_right(1);
            } else {
                hands.rotate_left(1);
            }
        }
    }
    picks
}

/// 席0がこの手番に pack[i] を取ったとき、8手後に戻ってくるパック。
fn wheel(pack: &[Card], i: usize, turn: usize) -> Vec<Card> {
    let mut rest: Vec<Card> = pack[..i].iter().chain(&pack[i + 1..]).copied().collect();
    for later in turn + 1..turn + SEATS {
        let k = top_rate(&rest, later);
        rest.remove(k);
    }
    rest
}

/// 各ラウンドの1〜8手目に席0が初めて見るパックと、取れる（初回, 8手後）の組。
pub struct Visit {
    pub step: usize,
    pub pack: Vec<Card>,
    /// 昇順で重複なし。
    pub pairs: Vec<(Card, Card)>,
}

impl Visit {
    fn new(step: usize, pack: &[Card]) -> Visit {
        let turn = step % PACK_SIZE;
        let mut pairs = Vec::new();
        if turn < WHEEL {
            for (i, &a) in pack.iter().enumerate() {
                pairs.extend(wheel(pack, i, turn).into_iter().map(|b| (a, b)));
            }
        }
        pairs.sort_unstable();
        pairs.dedup();
        Visit {
            step,
            pack: pack.to_vec(),
            pairs,
        }
    }

    /// 初回に a、8手後に b を取れるか。
    pub fn has_pair(&self, a: Card, b: Card) -> bool {
        self.pairs.binary_search(&(a, b)).is_ok()
    }
}

/// 席0が初めて見る24パック。他席は過去のピックを覚えていないので、席0の取り方によらず決まる。
pub fn visits(opened: &[Pack]) -> Vec<Visit> {
    let mut seen = Vec::new();
    draft(opened, |step, pack| {
        if step % PACK_SIZE < FIRST {
            seen.push(Visit::new(step, pack));
        }
        0
    });
    seen
}
