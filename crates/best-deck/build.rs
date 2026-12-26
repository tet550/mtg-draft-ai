//! ビルドスクリプト: packs.csv.gz（ドラフトごとの、手番ごとのピックとパック）を展開し、固定長のレコードを並べた
//! ファイル（OUT_DIR/tables.bin）にする。実行のたびに展開しないよう、ビルドのときに一度だけ行う。
//!
//! レコードは卓ごとに、draft_id（32文字の ASCII）、42手のピック、42手のパック（手番 t のパックは 14 - t % 14 枚）。
//! カードIDは2バイト（リトルエンディアン）。
//!
//! 環境変数 BEST_DECK_TABLES があれば、その数だけ先頭の卓を入れる（大きさを抑えるサイト用。scripts/build_web.py）。

#[path = "build/csv.rs"]
mod csv;
#[path = "build/gzip.rs"]
mod gzip;

use std::env;
use std::fs;
use std::path::Path;

const PACK_SIZE: usize = 14;
const TURNS: usize = 3 * PACK_SIZE;
const ID: usize = 32;
const LIMIT: &str = "BEST_DECK_TABLES";

fn main() {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/trk/packs.csv.gz");
    println!("cargo::rerun-if-changed={}", path.display());
    println!("cargo::rerun-if-env-changed={LIMIT}");
    let limit = env::var(LIMIT).map_or(usize::MAX, |n| {
        n.parse()
            .unwrap_or_else(|_| panic!("{LIMIT} が整数ではありません: {n}"))
    });
    let tables =
        load(&path, limit).unwrap_or_else(|e| panic!("data/trk のデータを読めません: {e}"));
    let out = Path::new(&env::var("OUT_DIR").expect("OUT_DIR がありません")).join("tables.bin");
    fs::write(&out, tables).unwrap_or_else(|e| panic!("{} に書けません: {e}", out.display()));
}

fn load(path: &Path, limit: usize) -> Result<Vec<u8>, String> {
    let file = "packs.csv.gz";
    let bytes = fs::read(path).map_err(|e| format!("{file} を読めません: {e}"))?;
    let bytes = gzip::decompress(&bytes)?;
    let text =
        std::str::from_utf8(&bytes).map_err(|_| format!("{file} が UTF-8 ではありません"))?;
    let mut lines = text.lines().filter(|line| !line.is_empty());
    let header = csv::fields(lines.next().ok_or(format!("{file} が空です"))?);
    let draft = csv::column(&header, "draft_id", file)?;
    let picks = csv::column(&header, "picks", file)?;
    let packs = csv::column(&header, "packs", file)?;
    let mut out = Vec::with_capacity(text.len() / 3);
    for line in lines.take(limit) {
        let row = csv::fields(line);
        let cell = |k: usize| row.get(k).map_or("", |c| c.as_ref());
        let bad = || format!("{file} の行が不正です: {}", &line[..line.len().min(100)]);
        let id = cell(draft);
        if id.len() != ID || !id.is_ascii() {
            return Err(bad());
        }
        out.extend(id.as_bytes());
        let mut cards = |text: &str, size: usize| -> Result<(), String> {
            let mut count = 0;
            for token in text.split_whitespace() {
                let card: u16 = token.parse().map_err(|_| bad())?;
                out.extend(card.to_le_bytes());
                count += 1;
            }
            if count == size { Ok(()) } else { Err(bad()) }
        };
        cards(cell(picks), TURNS)?;
        let mut turns = 0;
        for (t, pack) in cell(packs).split('|').enumerate() {
            cards(pack, PACK_SIZE - t % PACK_SIZE)?;
            turns += 1;
        }
        if turns != TURNS {
            return Err(bad());
        }
    }
    Ok(out)
}
