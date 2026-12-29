//! scripts/deck_winrate.py のうち、最高デッキに使う部分: カードの性質、推定勝率と要素ごとの点数、その表示。
//!
//! 浮動小数点の計算は Python と同じ順に行い、同じ値を出す。Python の sum() は補正つきの和（py_sum）。

use crate::data::{Card, DECK, data};

pub const COLORS: &str = "WUBRG";
const COLOR_NAMES: [&str; 5] = ["白", "青", "黒", "赤", "緑"];
pub const LATE: usize = 5; // 色マナがそろうのを、マナ総量のターンの何ターン後まで待つか
const HEAVY: usize = 5; // マナカーブは、マナ総量がこれ以上のカードの枚数で測る

/// テーマの素材を枚数で数えるか、名前の種類で数えるか。
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Unit {
    Count,
    Names,
}

impl Unit {
    fn label(self) -> &'static str {
        match self {
            Unit::Count => "枚",
            Unit::Names => "種類",
        }
    }
}

/// テーマ名と素材の数え方。見返りと素材の条件は payoffs と members。
pub const THEMES: [(&str, Unit); 5] = [
    ("アーティファクト・クリーチャー", Unit::Count),
    ("クリーチャーでない呪文", Unit::Count),
    ("クリンゴン", Unit::Count),
    ("ジレンマ", Unit::Count),
    ("ストレンジ・ニュー・ワールド", Unit::Names),
];
/// 素材を土地の名前の種類で数えるテーマ。
pub const NAMED: usize = {
    let mut i = 0;
    while !matches!(THEMES[i].1, Unit::Names) {
        i += 1;
    }
    i
};

/// Python 3.12 以降の sum(): 浮動小数点数を Neumaier の方法で補正しながら足す。最初の値は 0 + x。
pub fn py_sum(values: impl IntoIterator<Item = f64>) -> f64 {
    let mut values = values.into_iter();
    let Some(first) = values.next() else {
        return 0.0;
    };
    let (mut sum, mut error) = (0.0 + first, 0.0f64);
    for x in values {
        let t = sum + x;
        if sum.abs() >= x.abs() {
            error += (sum - t) + x;
        } else {
            error += (x - t) + sum;
        }
        sum = t;
    }
    if error != 0.0 && error.is_finite() {
        sum += error;
    }
    sum
}

/// 色のビット（W, U, B, R, G の順に 1, 2, 4, 8, 16）。
pub fn color_bit(color: char) -> u8 {
    COLORS.find(color).map_or(0, |i| 1 << i)
}

fn color_bits(text: &str) -> u8 {
    text.chars().fold(0, |bits, c| bits | color_bit(c))
}

/// 必要な色マナの記号（混成は2色）。並び順と区別は文字列で、色の重なりはビットで調べる。
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Key {
    pub text: String,
    pub bits: u8,
}

/// カードの性質: 土地か、出せる色、起動型能力のコストの色、必要な色マナ（記号の初出順）、ターン、
/// テーマの見返り・素材か。
#[derive(Clone, Debug)]
pub struct Traits {
    pub land: bool,
    pub sources: u8,
    pub uses: u8,
    pub needs: Vec<(Key, usize)>,
    pub turn: usize,
    pub payoff: [bool; 5],
    pub member: [bool; 5],
}

/// read_card と同じ判定。正規表現は使わず、同じ結果になる文字列の探索で書く。
pub fn traits(kind: &str, oracle: &str, cost: &str, cmc: f64) -> Traits {
    let text = strip(oracle, '(', ')');
    // 生み出すトークンの能力（引用符の中）は、その土地自身が出せる色に数えない。
    let mana = strip(oracle, '"', '"');
    let sources = if mana.contains("Add one mana of any color")
        || mana.contains("earch your library for a basic land")
    {
        color_bits(COLORS)
    } else {
        tapped_colors(&mana)
    };
    Traits {
        land: kind.contains("Land"),
        sources,
        uses: ability_colors(&strip(&text, '"', '"')),
        needs: needs(cost),
        turn: (cmc as usize).max(1),
        payoff: payoffs(&text),
        member: members(kind, &text),
    }
}

/// re.sub(r"\([^)]*\)", "", s) と re.sub(r'"[^"]*"', "", s): 開きから次の閉じまでを除く。閉じがなければ残す。
fn strip(s: &str, open: char, close: char) -> String {
    let mut out = String::with_capacity(s.len());
    let mut rest = s;
    while let Some(start) = rest.find(open) {
        let inner = &rest[start + open.len_utf8()..];
        let Some(end) = inner.find(close) else {
            break;
        };
        out.push_str(&rest[..start]);
        rest = &inner[end + close.len_utf8()..];
    }
    out.push_str(rest);
    out
}

/// re.findall(r"\{T\}: Add ([^.]*)\.", mana) の各部分に含まれる色。
fn tapped_colors(mana: &str) -> u8 {
    const ADD: &str = "{T}: Add ";
    let (mut bits, mut rest) = (0, mana);
    while let Some(start) = rest.find(ADD) {
        let after = &rest[start + ADD.len()..];
        let Some(end) = after.find('.') else {
            break;
        };
        bits |= color_bits(&after[..end]);
        rest = &after[end + 1..];
    }
    bits
}

/// 起動型能力のコスト（各行の最初の「:」より前）の記号（re.findall(r"\{[^}]+\}", cost)）にある色。
fn ability_colors(text: &str) -> u8 {
    let mut bits = 0;
    for line in text.split('\n') {
        let Some(colon) = line.find(':') else {
            continue;
        };
        let mut rest = &line[..colon];
        while let Some(start) = rest.find('{') {
            let after = &rest[start + 1..];
            let Some(end) = after.find('}') else {
                break;
            };
            bits |= color_bits(&after[..end]);
            rest = &after[end + 1..];
        }
    }
    bits
}

/// マナ・コストの記号（re.findall(r"\{[^}]+\}", cost)）ごとの色の文字。色のない記号は数えない。
fn needs(cost: &str) -> Vec<(Key, usize)> {
    let mut out: Vec<(Key, usize)> = Vec::new();
    let mut rest = cost;
    while let Some(start) = rest.find('{') {
        let after = &rest[start + 1..];
        match after.find('}') {
            None => break,
            Some(0) => rest = after,
            Some(end) => {
                let text: String = after[..end]
                    .chars()
                    .filter(|&c| COLORS.contains(c))
                    .collect();
                if !text.is_empty() {
                    match out.iter_mut().find(|(key, _)| key.text == text) {
                        Some((_, n)) => *n += 1,
                        None => {
                            let bits = color_bits(&text);
                            out.push((Key { text, bits }, 1));
                        }
                    }
                }
                rest = &after[end + 1..];
            }
        }
    }
    out
}

/// テーマごとの見返りのテキスト（deck_winrate.THEMES の正規表現と同じ判定）。
fn payoffs(text: &str) -> [bool; 5] {
    let any = |patterns: &[String]| patterns.iter().any(|p| text.contains(p.as_str()));
    let mut artifact: Vec<String> = Vec::new();
    for a in ["Artifact", "artifact"] {
        for plural in ["", "s"] {
            for tail in ["you control", "spell", "card"] {
                artifact.push(format!("{a} creature{plural} {tail}"));
            }
        }
    }
    artifact.extend(
        [
            "for artifact creatures",
            "nonartifact creature",
            "nontoken artifact you control",
        ]
        .map(String::from),
    );
    let mut noncreature = vec!["cast a noncreature spell this turn".to_string()];
    for w in ["Whenever", "whenever"] {
        for who in ["you", "a player"] {
            for verb in ["cast", "casts"] {
                noncreature.push(format!("{w} {who} {verb} a noncreature"));
            }
        }
    }
    [
        any(&artifact),
        any(&noncreature),
        [
            "Klingon you control",
            "sacrificed a Klingon",
            "Target Klingon",
        ]
        .iter()
        .any(|p| text.contains(p)),
        text.contains("dilemma"),
        text.contains("differently named lands"),
    ]
}

/// テーマごとの素材の条件。
fn members(kind: &str, text: &str) -> [bool; 5] {
    // re.search(r"[Cc]reate[^.]*artifact creature token", text)
    let creates = text.match_indices("reate").any(|(at, _)| {
        let after = &text[at + "reate".len()..];
        at > 0
            && matches!(text.as_bytes()[at - 1], b'C' | b'c')
            && after[..after.find('.').unwrap_or(after.len())].contains("artifact creature token")
    });
    [
        kind.contains("Artifact") && kind.contains("Creature") || creates,
        !kind.contains("Creature") && !kind.contains("Land"),
        kind.contains("Klingon") || text.contains("Klingon Warrior creature token"),
        text.contains('•'),
        kind.contains("Land"),
    ]
}

fn comb(n: usize, k: usize) -> u128 {
    if k > n {
        return 0;
    }
    let k = k.min(n - k);
    (0..k).fold(1u128, |acc, i| acc * (n - i) as u128 / (i + 1) as u128)
}

/// draws枚引いて、sources枚ある色源が need枚に届かない確率。分子と分母は整数で正確に求め、最後に1回だけ割る。
pub fn short(size: usize, sources: usize, draws: usize, need: usize) -> f64 {
    let numerator: u128 = (0..need)
        .filter(|&k| k <= draws)
        .map(|k| comb(sources, k) * comb(size - sources, draws - k))
        .sum();
    // 60枚のデッキまでは、両方とも 2^53 未満なので誤差なく浮動小数点数になり、割り算は Python の整数の割り算と同じく
    // 正しく丸められる。それより多いと、最後の桁がずれることがある。
    numerator as f64 / comb(size, draws) as f64
}

/// 主な色: その色のマナ（混成を除く）を必要とするカードが4枚以上ある色。
pub fn main_colors(ids: &[Card]) -> String {
    colors(ids, 4)
}

/// その色のマナ（混成を除く）を必要とするカードが least 枚以上ある色。
pub(crate) fn colors(ids: &[Card], least: usize) -> String {
    let traits = &data().traits;
    let mut count = [0; 5];
    for &i in ids {
        for (key, _) in &traits[i as usize].needs {
            if key.text.len() == 1 {
                count[key.bits.trailing_zeros() as usize] += 1;
            }
        }
    }
    COLORS
        .chars()
        .zip(count)
        .filter(|&(_, n)| n >= least)
        .map(|(c, _)| c)
        .collect()
}

/// カードIDごとの枚数（初出順）。Python の Counter(ids) の並び。
pub fn counter(ids: &[Card]) -> Vec<(Card, usize)> {
    let mut out: Vec<(Card, usize)> = Vec::new();
    for &i in ids {
        match out.iter_mut().find(|(c, _)| *c == i) {
            Some((_, n)) => *n += 1,
            None => out.push((i, 1)),
        }
    }
    out
}

/// 推定勝率の要素: 名前、点数、説明。
pub struct Part {
    pub name: &'static str,
    pub points: f64,
    pub note: String,
}

/// 推定勝率（%）、要素ごとの点数、カード1枚あたりの点数（点数のあるカードだけ、初出順）。
pub struct Evaluation {
    pub winrate: f64,
    pub parts: Vec<Part>,
    pub points: Vec<(Card, f64)>,
}

struct Features {
    stuck: f64,
    /// 3色以上の色が要るか（タッチを含む）。
    third: bool,
    lands: f64,
    average: f64,
    heavy: f64,
    themes: [usize; 10],
}

/// デッキの特徴（deck_winrate.features）。枚数は40枚換算。
fn features(ids: &[Card]) -> Features {
    let d = data();
    let size = ids.len();
    let count = counter(ids);
    let lands: Vec<(u8, usize)> = count
        .iter()
        .filter(|&&(i, _)| d.traits[i as usize].land)
        .map(|&(i, n)| (d.traits[i as usize].sources, n))
        .collect();
    let mut stuck = 0.0;
    for &(i, n) in &count {
        let t = &d.traits[i as usize];
        let mut castable = 1.0;
        for (key, need) in &t.needs {
            let sources = lands
                .iter()
                .filter(|&&(s, _)| s & key.bits != 0)
                .map(|&(_, m)| m)
                .sum();
            let draws = size.min(7 + LATE + t.turn);
            castable *= 1.0
                - if size == DECK {
                    d.short40(sources, draws, *need)
                } else {
                    short(size, sources, draws, *need)
                };
        }
        stuck += n as f64 * (1.0 - castable);
    }
    let mut themes = [0; 10];
    for (k, &(_, unit)) in THEMES.iter().enumerate() {
        let traits = |i: Card| &d.traits[i as usize];
        themes[2 * k] = count
            .iter()
            .filter(|&&(i, _)| traits(i).payoff[k])
            .map(|&(_, n)| n)
            .sum();
        themes[2 * k + 1] = count
            .iter()
            .filter(|&&(i, _)| traits(i).member[k])
            .map(|&(_, n)| if unit == Unit::Names { 1 } else { n })
            .sum();
    }
    let turns: Vec<usize> = ids
        .iter()
        .map(|&i| &d.traits[i as usize])
        .filter(|t| !t.land)
        .map(|t| t.turn)
        .collect();
    let heavy = turns.iter().filter(|&&turn| turn >= HEAVY).count();
    // 範囲の外は試合が少ないため、土地は13枚・20枚、重いカードは1枚・8枚と同じ扱いにする。
    Features {
        stuck,
        third: colors(ids, 1).len() >= 3,
        lands: (((size - turns.len()) * 40) as f64 / size as f64).clamp(13.0, 20.0),
        average: turns.iter().sum::<usize>() as f64 / turns.len().max(1) as f64,
        heavy: ((heavy * 40) as f64 / size as f64).clamp(1.0, 8.0),
        themes,
    }
}

/// 推定勝率（deck_winrate.evaluate）。要素の点数の合計を平均勝率に足すと推定勝率になる。
pub fn evaluate(ids: &[Card]) -> Evaluation {
    let d = data();
    let m = &d.model;
    let colors = main_colors(ids);
    let own = m.color(&colors).unwrap_or_else(|| m.others()); // 3色以上のデッキは共通の点数だけを使う
    let points: Vec<(Card, f64)> = counter(ids)
        .into_iter()
        .filter_map(|(i, _)| {
            m.cards[i as usize].map(|p| (i, p + own.cards[i as usize].unwrap_or(0.0)))
        })
        .collect();
    let point = |i: Card| points.iter().find(|&&(c, _)| c == i).map(|&(_, p)| p);
    let total = py_sum(ids.iter().filter_map(|&i| point(i))) * 40.0 / ids.len() as f64;
    let mut parts = vec![
        Part {
            name: "カードの点数",
            points: total - m.deck_mean - own.mean,
            note: String::new(),
        },
        Part {
            name: "色の組",
            points: own.points,
            note: colors
                .chars()
                .map(|c| COLOR_NAMES[COLORS.find(c).unwrap()])
                .collect(),
        },
    ];
    let f = features(ids);
    // 土地の枚数の影響を表す式の項: 17枚との差、その2乗、差 × 土地以外の平均マナ総量（3.0との差）。
    // 40枚のデッキでは土地の枚数が整数なので、2乗は Python の ** 2 と同じく誤差がない。
    let by_land = |p: &[f64; 4], lands: f64| {
        let more = lands - 17.0;
        p[0] + py_sum([
            p[1] * more,
            p[2] * (more * more),
            p[3] * (more * (f.average - 3.0)),
        ])
    };
    let usual = by_land(&m.stuck_usual, f.lands); // 土地の枚数と平均マナ総量が同じデッキの平均
    parts.push(Part {
        name: "色の出やすさ",
        points: m.stuck_points * (f.stuck - usual)
            + m.third.points * (f.third as u8 as f64 - m.third.mean),
        note: format!(
            "色マナがそろわず出せない見込み {:.1}枚（土地の枚数と重さが同じデッキの平均 {usual:.1}枚）{}",
            f.stuck,
            if f.third { "・3色以上" } else { "" }
        ),
    });
    let worth = by_land(&m.lands, f.lands);
    parts.push(Part {
        name: "土地の枚数",
        points: worth,
        note: format!(
            "40枚換算 {:.1}枚・土地以外の平均マナ総量 {:.1}（最後の1枚の価値 {:+.1}点）",
            f.lands,
            f.average,
            worth - by_land(&m.lands, f.lands - 1.0)
        ),
    });
    let slope = py_sum(colors.chars().map(|c| m.heavy[COLORS.find(c).unwrap()]))
        / colors.len().max(1) as f64;
    let edge = if f.heavy == 1.0 {
        "以下"
    } else if f.heavy == 8.0 {
        "以上"
    } else {
        ""
    };
    let same = if m.color(&colors).is_some() {
        "同じ色"
    } else {
        "3色以上"
    };
    parts.push(Part {
        name: "マナカーブ",
        points: slope * (f.heavy - own.heavy),
        note: format!(
            "{HEAVY}マナ以上 {:.1}枚{edge}（{same}のデッキの平均 {:.1}枚）",
            f.heavy, own.heavy
        ),
    });
    for (k, &(name, unit)) in THEMES.iter().enumerate() {
        let (theme, payoff, member) = (&m.themes[k], f.themes[2 * k], f.themes[2 * k + 1]);
        if payoff > 0 {
            let unit = unit.label();
            parts.push(Part {
                name,
                points: theme.points * payoff as f64 * (member as f64 - theme.mean),
                note: format!("見返り {payoff}枚・素材 {member}{unit}（見返りを使うデッキの平均 {:.1}{unit}）", theme.mean),
            });
        }
    }
    Evaluation {
        winrate: m.average + py_sum(parts.iter().map(|p| p.points)),
        parts,
        points,
    }
}

/// 推定勝率と要素ごとの点数、カード1枚あたりの点数の表示（deck_winrate.report）。
pub fn report(ids: &[Card]) -> String {
    let d = data();
    let e = evaluate(ids);
    let mut lines = vec![format!(
        "推定勝率 {:.1}%（平均 {:.1}%。17Lands利用者の平均的な腕前で、先後が半々の場合）\n",
        e.winrate, d.model.average
    )];
    for p in &e.parts {
        // round(p, 1) + 0: -0.0 を 0.0 にしてから表示する。
        let rounded: f64 = format!("{:.1}", p.points).parse().unwrap();
        let note = if p.note.is_empty() {
            String::new()
        } else {
            format!("  {}", p.note)
        };
        lines.push(format!("{:+6.1}  {}{note}", rounded + 0.0, p.name));
    }
    lines.push("\nカードの点数（1枚あたり。2色までのデッキではその色での評価）".to_string());
    let count = counter(ids);
    let mut points = e.points;
    points.sort_by(|a, b| b.1.partial_cmp(&a.1).unwrap().then(a.0.cmp(&b.0))); // 同じ点数はIDの順
    for (i, p) in points {
        let n = count.iter().find(|&&(c, _)| c == i).map_or(0, |&(_, n)| n);
        lines.push(format!("{p:+6.2}  {n} {}", d.cards[i as usize].japanese));
    }
    lines.join("\n")
}
