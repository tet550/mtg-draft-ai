//! 最高デッキのコマンド。引数と出力は scripts/best_deck.py と同じ。

use best_deck::{cli, data};

const USAGE: &str = "使い方: best-deck [--table N] [--tables N]

最高デッキ: 17Lands の実際のドラフトの卓で、席0（17Lands の利用者）が取れたカードから組める最も推定勝率の高いデッキを探す。

  --table N   卓の番号（packs.csv.gz の行の位置、0から数える）。既定は0
  --tables N  卓の数。2以上なら --table からの各卓の結果を CSV で標準出力に書く
";

fn main() {
    let mut options = [("--table", None), ("--tables", None)];
    if let Some(arg) = cli::arguments(USAGE, &mut options).first() {
        cli::fail(USAGE, &format!("不明な引数です: {arg}"));
    }
    let [(_, table), (_, tables)] = options;
    let (table, tables) = (table.unwrap_or(0), tables.unwrap_or(1));
    let table = cli::number(USAGE, "--table", table);
    if tables == 1 {
        cli::print(best_deck::show(table));
    } else {
        let header = "table,draft_id,colors,lands,winrate,cards";
        cli::write_rows(header, table, tables, data::tables(), best_deck::row);
    }
}
