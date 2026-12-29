//! 埋め込んだデータ（data/trk）。最初に使うときに一度だけ読む。

use crate::json::Json;
use crate::winrate::{self, LATE, THEMES, Traits};
use std::sync::OnceLock;

/// カードID（cards.json の並び）。
pub type Card = u16;
pub const PACK_SIZE: usize = 14;
pub const ROUNDS: usize = 3;
/// 手番の数。手番は0〜41（ラウンド × 14 + ラウンド内の手番）。
pub const TURNS: usize = ROUNDS * PACK_SIZE;
pub const DECK: usize = 40;

const CARDS_JSON: &str = include_str!("../../../data/trk/cards.json");
const CARDS_JA_JSON: &str = include_str!("../../../data/trk/cards_ja.json");
const MODEL_JSON: &str = include_str!("../../../data/trk/deck_model.json");
/// packs.csv.gz をビルドのときに展開したもの（build.rs）。卓ごとの固定長のレコードを並べる。
const TABLES_BIN: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/tables.bin"));
const ID: usize = 32; // draft_id の文字数
const SEEN: usize = ROUNDS * PACK_SIZE * (PACK_SIZE + 1) / 2; // 席0が見るカードの枚数（42手のパックの合計）
const RECORD: usize = ID + 2 * (TURNS + SEEN);
/// sealed.csv.gz を同じく展開したもの。
const POOLS_BIN: &[u8] = include_bytes!(concat!(env!("OUT_DIR"), "/pools.bin"));
/// シールドのプールのカードの枚数の上限（6パック。パックに入っている基本土地は数えない）。
pub const POOL: usize = 6 * PACK_SIZE;
/// シールドの利用者のデッキの枚数の上限。
pub const LARGEST: usize = 60;
const POOL_RECORD: usize = ID + 2 + 2 * (POOL + LARGEST);

pub struct CardInfo {
    pub name: String,
    pub japanese: String,
    pub creature: bool,
    pub cmc: f64,
}

/// 点数と、平均的なデッキでの値。
pub struct Item {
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
    /// 3色以上の色が要るデッキ（タッチを含む）の点数。
    pub third: Item,
    pub lands: [f64; 4],
    /// W, U, B, R, G の順。
    pub heavy: [f64; 5],
    /// winrate::THEMES の順。
    pub themes: [Item; 5],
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

pub struct Data {
    pub cards: Vec<CardInfo>,
    pub traits: Vec<Traits>,
    /// 色マナがそろうのを待つ枚数（deck_winrate と同じ）。
    pub draws: Vec<usize>,
    /// W, U, B, R, G の基本土地のカードID。
    pub basic: [Card; 5],
    pub model: Model,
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
    let item = |value: &Json| -> Result<Item, String> {
        Ok(Item {
            points: value.get("points")?.number()?,
            mean: value.get("mean")?.number()?,
        })
    };
    let themes = json.get("themes")?;
    let theme = |k: usize| themes.get(THEMES[k].0).and_then(item);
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
        third: item(json.get("third")?)?,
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

/// 卓: 17Lands のドラフト1回。席0は17Lands の利用者で、手番ごとのピックと見たパック（カードIDの昇順）が実測されている。
pub struct Table {
    /// 卓の番号（packs.csv.gz の行の位置、0から数える）。
    pub number: usize,
    pub draft_id: &'static str,
    pub picks: Vec<Card>,
    pub packs: Vec<Vec<Card>>,
}

/// 卓の数（packs.csv.gz の行数）。
pub fn tables() -> usize {
    TABLES_BIN.len() / RECORD
}

/// 卓 number を読む。
pub fn table(number: usize) -> Result<Table, String> {
    let record = TABLES_BIN
        .get(number * RECORD..(number + 1) * RECORD)
        .ok_or(format!(
            "卓 {number} はありません（packs.csv.gz の行数より小さい番号を指定してください）"
        ))?;
    let draft_id =
        std::str::from_utf8(&record[..ID]).map_err(|_| "packs.csv.gz の draft_id が不正です")?;
    let mut cards = record[ID..]
        .as_chunks::<2>()
        .0
        .iter()
        .map(|&b| Card::from_le_bytes(b));
    let picks: Vec<Card> = cards.by_ref().take(TURNS).collect();
    let packs: Vec<Vec<Card>> = (0..TURNS)
        .map(|t| cards.by_ref().take(PACK_SIZE - t % PACK_SIZE).collect())
        .collect();
    let count = data().cards.len();
    match picks
        .iter()
        .chain(packs.iter().flatten())
        .find(|&&c| c as usize >= count)
    {
        Some(c) => Err(format!("packs.csv.gz に不明なカードID {c} があります")),
        None => Ok(Table {
            number,
            draft_id,
            picks,
            packs,
        }),
    }
}

/// シールドのプール: 17Lands の利用者が開けた6パックと、その成績。
pub struct Pool {
    /// プールの番号（sealed.csv.gz の行の位置、0から数える）。
    pub number: usize,
    pub draft_id: &'static str,
    /// 勝った試合と負けた試合の数。
    pub wins: usize,
    pub losses: usize,
    /// 基本土地を除くカード（カードIDの昇順）。
    pub cards: Vec<Card>,
    /// 最初に使ったデッキ（基本土地を含む。LARGEST 枚まで）。
    pub deck: Vec<Card>,
}

/// シールドのプールの数（sealed.csv.gz の行数）。
pub fn pools() -> usize {
    POOLS_BIN.len() / POOL_RECORD
}

/// プール number を読む。
pub fn pool(number: usize) -> Result<Pool, String> {
    let record = POOLS_BIN
        .get(number * POOL_RECORD..(number + 1) * POOL_RECORD)
        .ok_or(format!(
            "プール {number} はありません（sealed.csv.gz の行数より小さい番号を指定してください）"
        ))?;
    let draft_id =
        std::str::from_utf8(&record[..ID]).map_err(|_| "sealed.csv.gz の draft_id が不正です")?;
    let (pool, deck) = record[ID + 2..].split_at(2 * POOL);
    let cards = |bytes: &[u8]| -> Result<Vec<Card>, String> {
        let ids = bytes.as_chunks::<2>().0.iter();
        ids.map(|&b| Card::from_le_bytes(b))
            .filter(|&c| c != Card::MAX)
            .map(|c| match (c as usize) < data().cards.len() {
                true => Ok(c),
                false => Err(format!("sealed.csv.gz に不明なカードID {c} があります")),
            })
            .collect()
    };
    Ok(Pool {
        number,
        draft_id,
        wins: record[ID] as usize,
        losses: record[ID + 1] as usize,
        cards: cards(pool)?,
        deck: cards(deck)?,
    })
}

static DATA: OnceLock<Data> = OnceLock::new();

/// カード、点数。埋め込んだデータが壊れていれば panic する。
pub fn data() -> &'static Data {
    DATA.get_or_init(|| {
        Data::load().unwrap_or_else(|e| panic!("data/trk のデータを読めません: {e}"))
    })
}
