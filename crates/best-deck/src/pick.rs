//! ピック（先読み）: 候補ごとに、そのカードを取ったあとのドラフトを何通りも試し、仕上がるデッキの推定勝率の平均が
//! 最も高いカードを取る。使い方と精度は docs/pick.md を参照。
//!
//! この先のパックは、無作為に選んだほかの卓のものを使う。試すときのピックは、決まった取り方（Base）で進める。

use crate::data::{self, Card, PACK_SIZE, TURNS, Table, data, table, tables};
use crate::draft::{self, SEATS, WHEEL};
use crate::pyrandom::PyRandom;
use crate::search::estimate::{COMBOS, estimate};
use crate::winrate::{self, color_bit};
use crate::{columns, list, outline, pool_deck, solve};
use std::collections::HashMap;
use std::sync::OnceLock;

/// 候補1枚あたりの、試す回数の上限（既定）。
pub const SAMPLES: usize = 300;
const BATCH: usize = 30; // この回数ごとに、見込みの低い候補を外す
const CUT: f64 = 2.0; // 最もよい候補との差が、差の標準誤差のこの倍より大きい候補を外す
const PAIRS: usize = 10; // 2色の組の数
const SPELLS: usize = 23; // 決まった取り方で数える、土地以外のカードの枚数
const BLANK: f64 = -1.0; // 決まった取り方での、まだ取っていないカード1枚の点数

/// 決まった取り方で使う点数。
struct Points {
    /// 2色の組ごとの、組の点数。
    pairs: [f64; PAIRS],
    /// カードIDごとの、2色の組ごとの点数。唱えられないカードと土地は -∞。
    cards: Vec<[f64; PAIRS]>,
    /// カードIDごとの、色によらない点数。いくらでも足せる基本土地は -∞。
    plain: Vec<f64>,
}

fn points() -> &'static Points {
    static POINTS: OnceLock<Points> = OnceLock::new();
    POINTS.get_or_init(|| {
        let d = data();
        let pairs = || COMBOS.into_iter().filter(|colors| colors.len() == 2);
        let mut out = Points {
            pairs: [0.0; PAIRS],
            cards: vec![[f64::NEG_INFINITY; PAIRS]; d.cards.len()],
            plain: d.model.cards.iter().map(|p| p.unwrap_or(0.0)).collect(),
        };
        for &c in &d.basic {
            out.plain[c as usize] = f64::NEG_INFINITY;
        }
        for (p, colors) in pairs().enumerate() {
            let own = d.model.color(colors).unwrap();
            let mask = colors.chars().fold(0, |bits, c| bits | color_bit(c));
            out.pairs[p] = own.points - own.mean;
            for (c, t) in d.traits.iter().enumerate() {
                if !t.land && t.needs.iter().all(|(key, _)| key.bits & mask != 0) {
                    out.cards[c][p] = out.plain[c] + own.cards[c].unwrap_or(0.0);
                }
            }
        }
        out
    })
}

/// 決まった取り方: 2色の組ごとに、唱えられる土地以外のカードの点数の上位23枚の和と組の点数を足し、その最大を
/// 最も上げるカードを取る。上がるカードがなければ、色によらない点数が最も高いカードを取る。
#[derive(Clone)]
struct Base {
    sum: [f64; PAIRS],
    /// 高い順の点数。まだ取っていない分は BLANK。
    top: [[f64; SPELLS]; PAIRS],
}

impl Base {
    fn new() -> Base {
        Base {
            sum: points().pairs.map(|p| p + SPELLS as f64 * BLANK),
            top: [[BLANK; SPELLS]; PAIRS],
        }
    }

    fn gain(&self, pair: usize, point: f64) -> f64 {
        (point - self.top[pair][SPELLS - 1]).max(0.0)
    }

    fn choose(&self, pack: &[Card]) -> usize {
        let points = points();
        let value = |&c: &Card| {
            let cards = &points.cards[c as usize];
            let sums = (0..PAIRS).map(|p| self.sum[p] + self.gain(p, cards[p]));
            (
                sums.fold(f64::NEG_INFINITY, f64::max),
                points.plain[c as usize],
            )
        };
        let mut best = (value(&pack[0]), 0);
        for (i, card) in pack.iter().enumerate().skip(1) {
            let v = value(card);
            if v > best.0 {
                best = (v, i);
            }
        }
        best.1
    }

    fn take(&mut self, card: Card) {
        for (p, &point) in points().cards[card as usize].iter().enumerate() {
            let gain = self.gain(p, point);
            if gain > 0.0 {
                self.sum[p] += gain;
                let top = &mut self.top[p];
                let at = top.partition_point(|&x| x >= point);
                top.copy_within(at..SPELLS - 1, at + 1);
                top[at] = point;
            }
        }
    }
}

/// ラウンドの1〜6手目に見たパックのカードが、8手後に残っているオッズの対数。添字は（カードID, 手番）。
fn return_odds() -> &'static Vec<[f64; WHEEL]> {
    static ODDS: OnceLock<Vec<[f64; WHEEL]>> = OnceLock::new();
    ODDS.get_or_init(|| {
        let mut count = vec![[(0.0, 0.0); WHEEL]; data().cards.len()];
        for t in (0..tables()).map(|n| table(n).unwrap()) {
            for step in (0..TURNS).filter(|step| step % PACK_SIZE < WHEEL) {
                let mut rest = t.packs[step + SEATS].clone();
                let mut own = true;
                for &c in &t.packs[step] {
                    if own && c == t.picks[step] {
                        own = false; // 17Lands の利用者が取った1枚
                        continue;
                    }
                    let (seen, back) = &mut count[c as usize][step % PACK_SIZE];
                    *seen += 1.0;
                    if let Some(i) = rest.iter().position(|&x| x == c) {
                        rest.swap_remove(i);
                        *back += 1.0;
                    }
                }
            }
        }
        let odds = |k: usize, (seen, back): (f64, f64)| {
            // 記録の少ないカードは、すべてのカードの平均に近づける。
            let mean = (WHEEL - k) as f64 / (PACK_SIZE - 1 - k) as f64;
            let p = ((back + 4.0 * mean) / (seen + 4.0)).clamp(0.002, 0.998);
            (p / (1.0 - p)).ln()
        };
        count
            .iter()
            .map(|row| std::array::from_fn(|k| odds(k, row[k])))
            .collect()
    })
}

/// 候補の見込み。
pub struct Outlook {
    pub card: Card,
    /// 仕上がるデッキの推定勝率の平均。構成の範囲から外れたデッキは低く数える（estimate）。
    pub win: f64,
    /// 最もよい候補との差と、その標準誤差。最もよい候補では0。
    pub behind: f64,
    pub error: f64,
}

/// 候補ごとの、試した結果。
struct Trial {
    card: Card,
    picks: Vec<Option<Card>>,
    base: Base,
    wins: Vec<f64>,
}

fn mean(values: &[f64]) -> f64 {
    values.iter().sum::<f64>() / values.len() as f64
}

/// 同じ見本での差 a - b の平均と標準誤差。
fn gap(a: &[f64], b: &[f64]) -> (f64, f64) {
    let gaps: Vec<f64> = a.iter().zip(b).map(|(a, b)| a - b).collect();
    let m = mean(&gaps);
    let variance = mean(&gaps.iter().map(|x| (x - m) * (x - m)).collect::<Vec<_>>());
    (m, (variance / gaps.len() as f64).sqrt())
}

/// 1回のドラフトのピック。draft::draft に渡すときは `|step, pack| picker.pick(step, pack)`。
pub struct Picker {
    samples: usize,
    skip: Option<usize>,
    rng: PyRandom,
    /// 手番ごとの、見たパック（分からなければ空）と取ったカード。
    packs: Vec<Vec<Card>>,
    picks: Vec<Option<Card>>,
    base: Base,
    /// 直前の pick で比べた、候補ごとの見込み。
    last: Vec<Outlook>,
}

impl Picker {
    /// samples は候補1枚あたりの試す回数の上限。skip は見本に使わない卓（その卓でドラフトするとき）で、乱数の種にもする。
    pub fn new(samples: usize, skip: Option<usize>) -> Picker {
        Picker {
            samples,
            skip,
            rng: PyRandom::new(skip.unwrap_or(0) as i64),
            packs: Vec::new(),
            picks: Vec::new(),
            base: Base::new(),
            last: Vec::new(),
        }
    }

    /// パック pack（分からなければ空）からカードを取る。取れるカードがない手番は None。
    pub fn take(&mut self, pack: &[Card], card: Option<Card>) {
        self.packs.push(pack.to_vec());
        self.picks.push(card);
        if let Some(card) = card {
            self.base.take(card);
        }
    }

    /// 手番 step のパックから取るカードの位置。取ったものとして記録する。
    pub fn pick(&mut self, step: usize, pack: &[Card]) -> usize {
        while self.picks.len() < step {
            self.take(&[], None);
        }
        self.last = self.compare(pack, true);
        let card = self.last[0].card;
        self.take(pack, Some(card));
        pack.iter().position(|&c| c == card).unwrap()
    }

    /// 今の手番のパックの、候補ごとの見込み。よい順。どの候補も上限の回数まで試す。
    pub fn outlook(&mut self, pack: &[Card]) -> Vec<Outlook> {
        self.compare(pack, false)
    }

    /// 候補ごとの見込み。よい順。quick なら、最もよい候補と差のついた候補を途中で外し、1枚に絞れたら終える。
    fn compare(&mut self, pack: &[Card], quick: bool) -> Vec<Outlook> {
        let mut cards = pack.to_vec();
        cards.sort_unstable();
        cards.dedup();
        // 基本土地はいくらでも足せるので、ほかのカードがあれば候補にしない。
        let basic = |c: &Card| data().basic.contains(c);
        if !cards.iter().all(basic) {
            cards.retain(|c| !basic(c));
        }
        // 見込みが同じなら、色によらない点数の高いカードを先にする。
        let plain = &points().plain;
        cards.sort_by(|&a, &b| plain[b as usize].total_cmp(&plain[a as usize]));
        let mut trials: Vec<Trial> = cards
            .into_iter()
            .map(|card| {
                let mut trial = Trial {
                    card,
                    picks: self.picks.clone(),
                    base: self.base.clone(),
                    wins: Vec::with_capacity(self.samples),
                };
                trial.picks.push(Some(card));
                trial.base.take(card);
                trial
            })
            .collect();
        let mut alive: Vec<usize> = (0..trials.len()).collect();
        let lead = loop {
            let done = trials[alive[0]].wins.len();
            for _ in 0..BATCH.min(self.samples - done) {
                let sample = self.sample(pack);
                for &k in &alive {
                    let t = &mut trials[k];
                    t.wins
                        .push(finish(&sample, t.picks.clone(), t.base.clone()));
                }
            }
            let mut lead = alive[0];
            for &k in &alive {
                if gap(&trials[k].wins, &trials[lead].wins).0 > 1e-9 {
                    lead = k;
                }
            }
            if quick {
                alive.retain(|&k| {
                    let (behind, error) = gap(&trials[lead].wins, &trials[k].wins);
                    behind <= CUT * error
                });
            }
            if (quick && alive.len() == 1) || trials[lead].wins.len() >= self.samples {
                break lead;
            }
        };
        let win = mean(&trials[lead].wins);
        let mut out: Vec<Outlook> = trials
            .iter()
            .map(|t| {
                let (behind, error) = gap(&trials[lead].wins, &t.wins);
                Outlook {
                    card: t.card,
                    win: win - behind,
                    behind,
                    error,
                }
            })
            .collect();
        let best = out.remove(lead);
        out.sort_by(|a, b| a.behind.total_cmp(&b.behind));
        out.insert(0, best);
        out
    }

    /// この先のパックの見本: 無作為に選んだ卓。ただし、このラウンドで見たパック（今のパック pack を含む）が8手後に
    /// 戻るときの中身は、見たパックから、カードごとの戻りやすさに応じて無作為に残す。
    fn sample(&mut self, pack: &[Card]) -> Table {
        let number = loop {
            let n = self.rng.below(tables());
            if Some(n) != self.skip {
                break n;
            }
        };
        let mut sample = table(number).unwrap();
        let step = self.picks.len();
        let start = step / PACK_SIZE * PACK_SIZE;
        for k in 0..WHEEL {
            let first = start + k; // 初めて見た手番。同じパックが first + SEATS に戻る
            if first > step || first + SEATS <= step {
                continue;
            }
            let (mut rest, own) = if first == step {
                (pack.to_vec(), Card::MAX) // 取るカードは候補ごとに違うので、draft::wheel で除く
            } else if let Some(own) = self.picks[first] {
                (self.packs[first].clone(), own)
            } else {
                continue; // 取ったカードが分からない
            };
            if rest.is_empty() {
                continue; // 見たパックが分からない
            }
            if let Some(i) = rest.iter().position(|&c| c == own) {
                rest.remove(i);
            }
            let mut order: Vec<(f64, Card)> = rest
                .into_iter()
                .map(|c| {
                    let noise = -(-self.rng.random().max(f64::MIN_POSITIVE).ln()).ln();
                    (return_odds()[c as usize][k] + noise, c)
                })
                .collect();
            order.sort_unstable_by(|a, b| b.0.total_cmp(&a.0));
            order.truncate(WHEEL - k);
            sample.packs[first + SEATS] = order.into_iter().map(|(_, c)| c).collect();
            sample.picks[first] = own;
        }
        sample
    }
}

/// 見本の卓 sample で、picks まで取ったあとを決まった取り方で最後まで取り、組めるデッキの推定勝率を見積もる。
fn finish(sample: &Table, picks: Vec<Option<Card>>, mut base: Base) -> f64 {
    let picks = draft::resume(sample, picks, |_, pack| {
        let i = base.choose(pack);
        base.take(pack[i]);
        i
    });
    let cards: Vec<Card> = picks.into_iter().flatten().collect();
    estimate(&cards)
}

/// 取ったカードと今のパックのリストを読む。「パック」の行の前が取ったカード、後が今のパック。
///
/// 1行に1枚で、デッキリストと同じく枚数（「2 カード名」）や「(TRK) 123」が付いていてもよい。名前は日英どちらでもよく、
/// 記号、空白、大文字と小文字の違いは区別しない。
fn parse(text: &str) -> Result<(Vec<Card>, Vec<Card>), String> {
    let key = |name: &str| -> String {
        let letters = name.chars().filter(|&c| c.is_alphanumeric() || c == '_');
        letters.flat_map(char::to_lowercase).collect()
    };
    let mut ids = HashMap::new();
    for (id, card) in data().cards.iter().enumerate() {
        ids.insert(key(&card.name), id as Card);
        ids.insert(key(&card.japanese), id as Card);
    }
    let find = |name: &str| -> Option<Card> {
        let name = name.trim();
        let short = name.rfind(" (").map_or(name, |i| &name[..i]);
        ids.get(&key(name))
            .or_else(|| ids.get(&key(short)))
            .copied()
    };
    let (mut pool, mut pack) = (Vec::new(), None::<Vec<Card>>);
    for line in text.trim_start_matches('\u{feff}').lines().map(str::trim) {
        if line.is_empty() {
            continue;
        }
        if line == "パック" || line.eq_ignore_ascii_case("pack") {
            pack = Some(Vec::new());
            continue;
        }
        let (count, name) = match line.split_once(char::is_whitespace) {
            Some((n, name)) => match n.trim_end_matches(['x', 'X']).parse() {
                Ok(count) => (count, name),
                Err(_) => (1, line),
            },
            None => (1, line),
        };
        let card = find(name).ok_or(format!("カードが見つかりません: {line}"))?;
        let cards = pack.as_mut().unwrap_or(&mut pool);
        cards.extend(std::iter::repeat_n(card, count));
    }
    let pack =
        pack.ok_or("「パック」の行の後に、今のパックのカードを1行に1枚ずつ書いてください")?;
    if pool.len() >= TURNS {
        return Err(format!(
            "取ったカードが{}枚あります（ドラフトは{TURNS}手なので、{}枚まで）",
            pool.len(),
            TURNS - 1
        ));
    }
    let size = PACK_SIZE - pool.len() % PACK_SIZE;
    if pack.len() != size {
        let turn = turn(pool.len());
        return Err(format!(
            "取ったカードが{}枚なら{turn}で、パックは{size}枚のはずですが、{}枚あります",
            pool.len(),
            pack.len()
        ));
    }
    Ok((pool, pack))
}

fn turn(step: usize) -> String {
    format!(
        "{}パック目の{}手目",
        step / PACK_SIZE + 1,
        step % PACK_SIZE + 1
    )
}

/// 最もよい候補より behind だけ低い見込みの、差の表示。
fn difference(behind: f64) -> String {
    let text = format!("{:+.1}", -behind);
    if ["-0.0", "+0.0"].contains(&text.as_str()) {
        "0.0".to_string()
    } else {
        text
    }
}

/// parse のリストの、今のパックの候補の表示（見込みのよい順）。
pub fn rank(text: &str, samples: usize) -> Result<String, String> {
    let (pool, pack) = parse(text)?;
    let mut picker = Picker::new(samples, None);
    for &card in &pool {
        picker.take(&[], Some(card));
    }
    let mut lines = vec![format!(
        "{}（取ったカード {}枚）\n\n見込み  差（±は標準誤差）",
        turn(pool.len()),
        pool.len()
    )];
    for (k, o) in picker.outlook(&pack).iter().enumerate() {
        let behind = match k {
            0 => String::new(),
            _ => format!("{:>4} ±{:.1}", difference(o.behind), o.error),
        };
        let name = &data().cards[o.card as usize].japanese;
        lines.push(format!("{:5.1}%  {behind:10}  {name}", o.win));
    }
    Ok(lines.join("\n"))
}

/// 卓を先読みでドラフトした結果。
struct Drafted {
    table: Table,
    picks: Vec<Option<Card>>,
    /// 手番ごとの、17Lands の利用者のカードを取ったときの見込みの低さ。候補になければ None。
    behind: Vec<Option<f64>>,
    /// 取ったカードで組めるデッキと推定勝率。
    deck: Result<(Vec<Card>, f64), String>,
}

fn play(number: usize, samples: usize) -> Result<Drafted, String> {
    let table = table(number)?;
    let mut picker = Picker::new(samples, Some(number));
    let mut behind = vec![None; TURNS];
    let picks = draft::draft(&table, |step, pack| {
        let at = picker.pick(step, pack);
        let human = picker.last.iter().find(|o| o.card == table.picks[step]);
        behind[step] = human.map(|o| o.behind);
        at
    });
    let pool: Vec<Card> = picks.iter().flatten().copied().collect();
    let deck = pool_deck(&pool);
    Ok(Drafted {
        table,
        picks,
        behind,
        deck,
    })
}

/// 卓を先読みでドラフトした結果の表示（組めるデッキと推定勝率の内訳、ピック）。
pub fn show(number: usize, samples: usize) -> Result<String, String> {
    let Drafted {
        table,
        picks,
        behind,
        deck,
    } = play(number, samples)?;
    let (deck, win) = deck?;
    let human =
        pool_deck(&table.picks).map_or("組めない".to_string(), |(_, win)| format!("{win:.1}%"));
    let mut rest = deck.clone();
    rest.retain(|c| !data().basic.contains(c));
    let used: Vec<bool> = picks
        .iter()
        .map(|card| {
            let at = rest.iter().position(|&c| Some(c) == *card);
            at.map(|i| rest.swap_remove(i)).is_some()
        })
        .collect();
    let mut lines = vec![
        format!("卓 {number}（ドラフト {}）を先読みでピックしたデッキ: {}", table.draft_id, outline(&deck)),
        format!(
            "推定勝率 {win:.1}%、17Lands の利用者のピックで組めるデッキ {human}、最高デッキ {:.1}%\n",
            solve(data::table(number)?)?.win
        ),
        winrate::report(&deck),
        String::new(),
        "ピック（* はデッキに入れるカード。括弧は、17Lands の利用者が違うカードを取った手番の、利用者のカードと、それを取ったときの見込みの差）".to_string(),
    ];
    let note = |step: usize| behind[step].map_or(String::new(), |x| format!(" {}", difference(x)));
    lines.extend(list(&table, &picks, &used, note));
    Ok(lines.join("\n"))
}

/// CSV の1行: table, draft_id, colors, lands, winrate, cards, picks（手番順のカードID。取れるカードがない手番は「-」）。
/// 組めるデッキがなければ、colors から cards までは空。
pub fn row(number: usize, samples: usize) -> Result<String, String> {
    let Drafted {
        table, picks, deck, ..
    } = play(number, samples)?;
    let deck = deck.map_or(",,,".to_string(), |(deck, win)| columns(&deck, win));
    let picks: Vec<String> = picks
        .iter()
        .map(|card| card.map_or("-".to_string(), |c| c.to_string()))
        .collect();
    Ok(format!(
        "{number},{},{deck},{}",
        table.draft_id,
        picks.join(" ")
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 決まった取り方で取ったカードでは、見積もりは、ほとんどの卓で pool_deck の推定勝率と同じになる。
    #[test]
    fn estimate_is_close_to_pool_deck() {
        let close = (0..20).filter(|&number| {
            let mut base = Base::new();
            let picks = draft::draft(&table(number).unwrap(), |_, pack| {
                let i = base.choose(pack);
                base.take(pack[i]);
                i
            });
            let cards: Vec<Card> = picks.into_iter().flatten().collect();
            pool_deck(&cards).is_ok_and(|(_, win)| (estimate(&cards) - win).abs() < 0.1)
        });
        let close = close.count();
        assert!(close > 16, "20卓のうち{close}卓");
    }

    #[test]
    fn parse_reads_picks_and_pack() {
        let card = |name| data().cards.iter().position(|c| c.name == name).unwrap() as Card;
        let (pool, pack) =
            parse("2 La'An Noonien-Singh, Security (TRK) 12\n\nパック\n森\n11 forest\n").unwrap();
        assert_eq!(pool, [card("La'An Noonien-Singh, Security"); 2]);
        assert_eq!(pack, [card("Forest"); 12]);
        assert!(parse("森\nパック\n森").is_err()); // 2手目のパックは13枚
    }
}
