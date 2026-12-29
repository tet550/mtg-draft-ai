//! ビルドスクリプト: data/trk の packs.csv.gz（ドラフトごとの、手番ごとのピックとパック）と sealed.csv.gz（シールドの
//! プール）を展開し、固定長のレコードを並べたファイル（OUT_DIR の tables.bin と pools.bin）にする。実行のたびに
//! 展開しないよう、ビルドのときに一度だけ行う。カードIDは2バイト（リトルエンディアン）。
//!
//! 環境変数 BEST_DECK_TABLES があれば、その数だけ先頭の卓とプールを入れる（大きさを抑えるサイト用。scripts/build_web.py）。

#[path = "build/csv.rs"]
mod csv;
#[path = "build/gzip.rs"]
mod gzip;

use std::env;
use std::fs;
use std::path::Path;

const PACK_SIZE: usize = 14;
const TURNS: usize = 3 * PACK_SIZE;
const POOL: usize = 6 * PACK_SIZE;
const LARGEST: usize = 60; // デッキの枚数の上限（scripts/fetch_trk.py）
const ID: usize = 32;
const LIMIT: &str = "BEST_DECK_TABLES";

fn main() {
    println!("cargo::rerun-if-env-changed={LIMIT}");
    let limit = env::var(LIMIT).map_or(usize::MAX, |n| {
        n.parse()
            .unwrap_or_else(|_| panic!("{LIMIT} が整数ではありません: {n}"))
    });
    let columns = ["draft_id", "picks", "packs"];
    write("tables.bin", load("packs.csv.gz", columns, limit, table));
    let columns = ["draft_id", "wins", "losses", "pool", "deck"];
    write("pools.bin", load("sealed.csv.gz", columns, limit, pool));
}

fn write(name: &str, records: Result<Vec<u8>, String>) {
    let records = records.unwrap_or_else(|e| panic!("data/trk のデータを読めません: {e}"));
    let out = Path::new(&env::var("OUT_DIR").expect("OUT_DIR がありません")).join(name);
    fs::write(&out, records).unwrap_or_else(|e| panic!("{} に書けません: {e}", out.display()));
}

/// data/trk/file の先頭の limit 行を、1行ずつ、列 columns の値から record でレコードにする。
fn load<const N: usize>(
    file: &str,
    columns: [&str; N],
    limit: usize,
    record: fn([&str; N]) -> Option<Vec<u8>>,
) -> Result<Vec<u8>, String> {
    let path = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../data/trk")
        .join(file);
    println!("cargo::rerun-if-changed={}", path.display());
    let bytes = fs::read(path).map_err(|e| format!("{file} を読めません: {e}"))?;
    let bytes = gzip::decompress(&bytes)?;
    let text =
        std::str::from_utf8(&bytes).map_err(|_| format!("{file} が UTF-8 ではありません"))?;
    let mut lines = text.lines().filter(|line| !line.is_empty());
    let header = csv::fields(lines.next().ok_or(format!("{file} が空です"))?);
    let mut at = [0; N];
    for (slot, name) in at.iter_mut().zip(columns) {
        *slot = csv::column(&header, name, file)?;
    }
    let mut out = Vec::with_capacity(text.len() / 3);
    for line in lines.take(limit) {
        let row = csv::fields(line);
        let cells = at.map(|k| row.get(k).map_or("", |c| c.as_ref()));
        let start: String = line.chars().take(100).collect();
        out.extend(record(cells).ok_or(format!("{file} の行が不正です: {start}"))?);
    }
    Ok(out)
}

/// 卓: draft_id（32文字の ASCII）、42手のピック、42手のパック（手番 t のパックは 14 - t % 14 枚）。
fn table([id, picks, packs]: [&str; 3]) -> Option<Vec<u8>> {
    let mut all = cards(picks)?;
    let packs: Vec<Vec<u16>> = packs.split('|').map(cards).collect::<Option<_>>()?;
    let sizes = packs.iter().map(Vec::len);
    let turns = all.len() == TURNS && sizes.eq((0..TURNS).map(|t| PACK_SIZE - t % PACK_SIZE));
    all.extend(packs.iter().flatten());
    turns.then(|| record(id, &[], &all))?
}

/// シールドのプール: draft_id、勝ちと負けの数（1バイトずつ）、プールの84枚、デッキの60枚。空きは u16::MAX で埋める。
fn pool([id, wins, losses, pool, deck]: [&str; 5]) -> Option<Vec<u8>> {
    let (mut all, deck) = (cards(pool)?, cards(deck)?);
    let fits = all.len() <= POOL && deck.len() <= LARGEST;
    all.resize(POOL, u16::MAX);
    all.extend(deck);
    all.resize(POOL + LARGEST, u16::MAX);
    let games = [wins.parse().ok()?, losses.parse().ok()?];
    fits.then(|| record(id, &games, &all))?
}

/// 空白区切りのカードID。
fn cards(text: &str) -> Option<Vec<u16>> {
    text.split_whitespace().map(|id| id.parse().ok()).collect()
}

fn record(id: &str, bytes: &[u8], cards: &[u16]) -> Option<Vec<u8>> {
    let known = id.len() == ID && id.is_ascii();
    let cards = cards.iter().flat_map(|c| c.to_le_bytes());
    known.then(|| {
        id.bytes()
            .chain(bytes.iter().copied())
            .chain(cards)
            .collect()
    })
}
