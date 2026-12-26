//! ビルドスクリプト: packs.csv.gz（開封直後のパック）を展開し、カードIDを2バイト（リトルエンディアン）ずつ
//! 並べたファイル（OUT_DIR/packs.bin）にする。実行のたびに展開しないよう、ビルドのときに一度だけ行う。

#[path = "src/csv.rs"]
mod csv;
#[path = "build/gzip.rs"]
mod gzip;

use std::env;
use std::fs;
use std::path::Path;

const PACK_SIZE: usize = 14;

fn main() {
    let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../data/trk/packs.csv.gz");
    println!("cargo::rerun-if-changed={}", path.display());
    let packs = load(&path).unwrap_or_else(|e| panic!("data/trk のデータを読めません: {e}"));
    let out = Path::new(&env::var("OUT_DIR").expect("OUT_DIR がありません")).join("packs.bin");
    fs::write(&out, packs).unwrap_or_else(|e| panic!("{} に書けません: {e}", out.display()));
}

/// パックごとに14枚のカードIDを2バイトずつ並べる。
fn load(path: &Path) -> Result<Vec<u8>, String> {
    let file = "packs.csv.gz";
    let bytes = fs::read(path).map_err(|e| format!("{file} を読めません: {e}"))?;
    let bytes = gzip::decompress(&bytes)?;
    let text =
        std::str::from_utf8(&bytes).map_err(|_| format!("{file} が UTF-8 ではありません"))?;
    let mut lines = text.lines().filter(|line| !line.is_empty());
    let header = csv::fields(lines.next().ok_or(format!("{file} が空です"))?);
    let cards = csv::column(&header, "cards", file)?;
    let mut out = Vec::with_capacity(text.len() / 3);
    for line in lines {
        let row = csv::fields(line);
        let mut size = 0;
        for token in row.get(cards).map_or("", |c| c.as_ref()).split_whitespace() {
            let card: u16 = token
                .parse()
                .map_err(|_| format!("{file} のパックが不正です: {line}"))?;
            out.extend(card.to_le_bytes());
            size += 1;
        }
        if size != PACK_SIZE {
            return Err(format!(
                "{file} のパックが{PACK_SIZE}枚ではありません: {line}"
            ));
        }
    }
    Ok(out)
}
