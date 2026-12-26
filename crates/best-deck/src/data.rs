//! 埋め込んだデータ（data/trk）。最初に使うときに一度だけ読む。

use crate::csv::{column, fields};
use crate::json::Json;
use crate::winrate::{self, LATE, THEMES, Traits};
use std::sync::OnceLock;

/// カードID（cards.json の並び）。
pub type Card = u16;
pub const PACK_SIZE: usize = 14;
pub type Pack = [Card; PACK_SIZE];
pub const DECK: usize = 40;

const CARDS_JSON: &str = include_str!("../../../data/trk/cards.json");
const CARDS_JA_JSON: &str = include_str!("../../../data/trk/cards_ja.json");
const MODEL_JSON: &str = include_str!("../../../data/trk/deck_model.json");
const PICK_RATES_CSV: &str = include_str!("../../../data/trk/pick_rates.csv");
/// packs.csv.gz をビルドのときに展開したもの（build/main.rs）。パックごとに14枚のカードIDを2バイトずつ並べる。
const PACKS_BIN: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/packs.bin"));

pub struct CardInfo {
    pub name: String,
    pub japanese: String,
    pub creature: bool,
    pub cmc: f64,
}

pub struct ThemeModel {
    pub points: f64,
    pub mean: f64,
}

pub struct ColorModel {
    pub name: String,
    pub points: f64,
    pub mean: f64,
    pub heavy: f64,
    /// カードIDごとの、その色の組での点数の補正。
    pub cards: Vec<Option<f64>>,
}

/// deck_model.json の点数。カードの点数はカードIDごとに引けるようにしてある。
pub struct Model {
    pub average: f64,
    pub deck_mean: f64,
    pub cards: Vec<Option<f64>>,
    pub stuck_points: f64,
    pub stuck_usual: [f64; 4],
    pub lands: [f64; 4],
    /// W, U, B, R, G の順。
    pub heavy: [f64; 5],
    /// winrate::THEMES の順。
    pub themes: [ThemeModel; 5],
    pub colors: Vec<ColorModel>,
}

impl Model {
    pub fn color(&self, name: &str) -> Option<&ColorModel> {
        self.colors.iter().find(|c| c.name == name)
    }

    /// 3色以上のデッキの点数（読み込むときに、あることを確かめてある）。
    pub fn others(&self) -> &ColorModel {
        self.color("他").unwrap()
    }
}

/// カードの取得率: ラウンド内の手番ごとの値と全体の値。
pub struct Rate {
    pub by_turn: [f64; PACK_SIZE],
    pub overall: f64,
}

pub struct Data {
    pub cards: Vec<CardInfo>,
    pub traits: Vec<Traits>,
    /// 色マナがそろうのを待つ枚数（deck_winrate と同じ）。
    pub draws: Vec<usize>,
    /// W, U, B, R, G の基本土地のカードID。
    pub basic: [Card; 5],
    pub model: Model,
    pub rates: Vec<Rate>,
    /// 40枚のデッキでの winrate::short の表。添字は（色源の数, 引く枚数, 必要な数）。
    short: Vec<f64>,
    short_need: usize,
}

impl Data {
    /// winrate::short(40, sources, draws, need) と同じ値を表から引く。
    pub fn short40(&self, sources: usize, draws: usize, need: usize) -> f64 {
        if sources <= DECK && draws <= DECK && need <= self.short_need {
            self.short[(sources * (DECK + 1) + draws) * (self.short_need + 1) + need]
        } else {
            winrate::short(DECK, sources, draws, need)
        }
    }

    fn load() -> Result<Data, String> {
        let japanese = Json::parse(CARDS_JA_JSON)?;
        let japanese = japanese.items()?;
        let mut cards = Vec::new();
        let mut traits = Vec::new();
        for (k, card) in Json::parse(CARDS_JSON)?.items()?.iter().enumerate() {
            let text = |key: &str| card.get(key).and_then(Json::text);
            let kind = text("type_line")?;
            let cmc = card.get("cmc")?.number()?;
            traits.push(winrate::traits(
                kind,
                text("oracle_text")?,
                text("mana_cost")?,
                cmc,
            ));
            cards.push(CardInfo {
                name: text("name")?.to_string(),
                japanese: japanese
                    .get(k)
                    .ok_or("cards_ja.json のカードが足りません")?
                    .get("name")?
                    .text()?
                    .to_string(),
                creature: kind.contains("Creature"),
                cmc,
            });
        }
        if cards.len() != japanese.len() || cards.len() > Card::MAX as usize {
            return Err("cards.json と cards_ja.json のカードの数が合いません".to_string());
        }
        let mut basic = [0; 5];
        for (slot, name) in basic
            .iter_mut()
            .zip(["Plains", "Island", "Swamp", "Mountain", "Forest"])
        {
            *slot = cards
                .iter()
                .position(|c| c.name == name)
                .ok_or(format!("{name} がありません"))? as Card;
        }
        let draws = traits.iter().map(|t| DECK.min(7 + LATE + t.turn)).collect();
        let model = load_model(&cards)?;
        let rates = load_rates(cards.len())?;
        let short_need = traits
            .iter()
            .flat_map(|t| t.needs.iter().map(|&(_, n)| n))
            .max()
            .unwrap_or(0);
        Ok(Data {
            cards,
            traits,
            draws,
            basic,
            model,
            rates,
            short: short_table(short_need),
            short_need,
        })
    }
}

/// 40枚のデッキでの winrate::short の表。分子と分母はパスカルの三角形の整数で求め、最後に1回だけ割る。
fn short_table(max_need: usize) -> Vec<f64> {
    let mut comb = [[0u64; DECK + 1]; DECK + 1];
    for n in 0..=DECK {
        comb[n][0] = 1;
        for k in 1..=n {
            comb[n][k] = comb[n - 1][k - 1] + comb[n - 1][k];
        }
    }
    let mut table = Vec::with_capacity((DECK + 1) * (DECK + 1) * (max_need + 1));
    for sources in 0..=DECK {
        for draws in 0..=DECK {
            for need in 0..=max_need {
                let numerator: u64 = (0..need.min(draws + 1))
                    .map(|k| comb[sources][k] * comb[DECK - sources][draws - k])
                    .sum();
                table.push(numerator as f64 / comb[DECK][draws] as f64);
            }
        }
    }
    table
}

fn load_model(cards: &[CardInfo]) -> Result<Model, String> {
    let json = Json::parse(MODEL_JSON)?;
    let by_card = |points: &Json| -> Result<Vec<Option<f64>>, String> {
        let entries = points.entries()?;
        cards
            .iter()
            .map(|card| {
                entries
                    .iter()
                    .find(|(name, _)| *name == card.name)
                    .map(|(_, p)| p.number())
                    .transpose()
            })
            .collect()
    };
    let four = |value: &Json| -> Result<[f64; 4], String> {
        let items = value.items()?;
        if items.len() != 4 {
            return Err("deck_model.json の係数が4つではありません".to_string());
        }
        Ok([
            items[0].number()?,
            items[1].number()?,
            items[2].number()?,
            items[3].number()?,
        ])
    };
    let heavy = json.get("heavy")?;
    let mut heavies = [0.0; 5];
    for (slot, color) in heavies.iter_mut().zip(winrate::COLORS.chars()) {
        *slot = heavy.get(&color.to_string())?.number()?;
    }
    let themes = json.get("themes")?;
    let theme = |k: usize| -> Result<ThemeModel, String> {
        let t = themes.get(THEMES[k].0)?;
        Ok(ThemeModel {
            points: t.get("points")?.number()?,
            mean: t.get("mean")?.number()?,
        })
    };
    let mut colors = Vec::new();
    for (name, c) in json.get("colors")?.entries()? {
        colors.push(ColorModel {
            name: name.clone(),
            points: c.get("points")?.number()?,
            mean: c.get("mean")?.number()?,
            heavy: c.get("heavy")?.number()?,
            cards: by_card(c.get("cards")?)?,
        });
    }
    let stuck = json.get("stuck")?;
    let model = Model {
        average: json.get("average")?.number()?,
        deck_mean: json.get("deck_mean")?.number()?,
        cards: by_card(json.get("cards")?)?,
        stuck_points: stuck.get("points")?.number()?,
        stuck_usual: four(stuck.get("usual")?)?,
        lands: four(json.get("lands")?)?,
        heavy: heavies,
        themes: [theme(0)?, theme(1)?, theme(2)?, theme(3)?, theme(4)?],
        colors,
    };
    model
        .color("他")
        .ok_or("deck_model.json に「他」の色の組がありません")?;
    Ok(model)
}

/// pick_rates.csv: カードIDごとの、ラウンド内の手番ごとの取得率と全体の取得率。空欄は直前の手番の値、1手目が空欄なら全体の値。
fn load_rates(count: usize) -> Result<Vec<Rate>, String> {
    let file = "pick_rates.csv";
    let mut lines = PICK_RATES_CSV.lines().filter(|line| !line.is_empty());
    let header = fields(lines.next().ok_or(format!("{file} が空です"))?);
    let id = column(&header, "id", file)?;
    let rate = column(&header, "rate", file)?;
    let mut turns = [0; PACK_SIZE];
    for (k, slot) in turns.iter_mut().enumerate() {
        *slot = column(&header, &format!("p{}", k + 1), file)?;
    }
    let number = |text: &str| {
        text.parse::<f64>()
            .map_err(|_| format!("{file} の数を読めません: {text}"))
    };
    let mut rates = Vec::new();
    for line in lines {
        let row = fields(line);
        let cell = |k: usize| row.get(k).map_or("", |c| c.as_ref());
        if cell(id).parse::<usize>().ok() != Some(rates.len()) {
            return Err(format!("{file} が cards.txt の順に並んでいません"));
        }
        let overall = if cell(rate).is_empty() {
            0.0
        } else {
            number(cell(rate))?
        };
        let mut last = overall;
        let mut by_turn = [0.0; PACK_SIZE];
        for (slot, &k) in by_turn.iter_mut().zip(&turns) {
            if !cell(k).is_empty() {
                last = number(cell(k))?;
            }
            *slot = last;
        }
        rates.push(Rate { by_turn, overall });
    }
    if rates.len() != count {
        return Err(format!("{file} が cards.txt の順に並んでいません"));
    }
    Ok(rates)
}

/// packs.csv.gz: 開封直後のパック（カードID）。
fn load_packs() -> Result<Vec<Pack>, String> {
    let packs: Vec<Pack> = PACKS_BIN
        .as_chunks::<{ 2 * PACK_SIZE }>()
        .0
        .iter()
        .map(|b| std::array::from_fn(|k| Card::from_le_bytes([b[2 * k], b[2 * k + 1]])))
        .collect();
    match packs
        .iter()
        .flatten()
        .find(|&&c| c as usize >= data().cards.len())
    {
        Some(c) => Err(format!("packs.csv.gz に不明なカードID {c} があります")),
        None => Ok(packs),
    }
}

static DATA: OnceLock<Data> = OnceLock::new();
static PACKS: OnceLock<Vec<Pack>> = OnceLock::new();

/// カード、点数、取得率。埋め込んだデータが壊れていれば panic する。
pub fn data() -> &'static Data {
    DATA.get_or_init(|| {
        Data::load().unwrap_or_else(|e| panic!("data/trk のデータを読めません: {e}"))
    })
}

/// 開封直後のパック（packs.csv.gz）。最初に呼んだときに展開する。
pub fn packs() -> &'static [Pack] {
    PACKS.get_or_init(|| {
        load_packs().unwrap_or_else(|e| panic!("data/trk のデータを読めません: {e}"))
    })
}
