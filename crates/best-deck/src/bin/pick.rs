//! ピック（先読み）のコマンド。使い方は docs/pick.md を参照。

use best_deck::{cli, data, pick};
use std::io::Read;

const USAGE: &str = "使い方: pick [ファイル] [--samples N]
        pick --table N [--tables N] [--samples N]

ピック（先読み）: 候補ごとに、そのカードを取ったあとのドラフトを何通りも試し、仕上がるデッキの推定勝率の平均が高い順に並べる。

  ファイル     取ったカード、「パック」の行、今のパックのカードを、1行に1枚ずつ書いたもの。省くと標準入力から読む
  --table N    ファイルの代わりに、17Lands の実際のドラフトの卓（packs.csv.gz の行の位置、0から数える）で、42手をピックする
  --tables N   卓の数。2以上なら --table からの各卓の結果を CSV で標準出力に書く
  --samples N  候補1枚あたりの、試す回数の上限。既定は300
";

fn main() {
    let mut options = [("--table", None), ("--tables", None), ("--samples", None)];
    let files = cli::arguments(USAGE, &mut options);
    let [(_, table), (_, tables), (_, samples)] = options;
    let samples = match samples.map(usize::try_from) {
        None => pick::SAMPLES,
        Some(Ok(n)) if n > 0 => n,
        Some(_) => cli::fail(USAGE, "--samples には1以上の整数を渡してください"),
    };
    let Some(table) = table.or(tables.and(Some(0))) else {
        let text = match &files[..] {
            [] => {
                let mut text = String::new();
                std::io::stdin().read_to_string(&mut text).map(|_| text)
            }
            [path] => std::fs::read_to_string(path),
            _ => cli::fail(USAGE, "ファイルは1つだけ渡してください"),
        };
        let text = text.map_err(|e| format!("リストを読めません: {e}"));
        return cli::print(text.and_then(|text| pick::rank(&text, samples)));
    };
    if !files.is_empty() {
        cli::fail(USAGE, "ファイルと --table は同時に使えません");
    }
    let table = cli::number(USAGE, "--table", table);
    match tables.unwrap_or(1) {
        1 => cli::print(pick::show(table, samples)),
        tables => cli::write_rows(
            "table,draft_id,colors,lands,winrate,cards,picks",
            table,
            tables,
            data::tables(),
            |number| pick::row(number, samples),
        ),
    }
}
