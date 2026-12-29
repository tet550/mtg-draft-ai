//! シールドの最高デッキのコマンド。使い方は docs/sealed.md を参照。

use best_deck::{cli, data, sealed};

const USAGE: &str = "使い方: sealed [--pool N] [--pools N]

シールドの最高デッキ: 17Lands の利用者が開けたプールから組める、最も推定勝率の高いデッキを探す。

  --pool N   プールの番号（sealed.csv.gz の行の位置、0から数える）。既定は0
  --pools N  プールの数。2以上なら --pool からの各プールの結果を CSV で標準出力に書く
";

fn main() {
    let mut options = [("--pool", None), ("--pools", None)];
    if let Some(arg) = cli::arguments(USAGE, &mut options).first() {
        cli::fail(USAGE, &format!("不明な引数です: {arg}"));
    }
    let [(_, pool), (_, pools)] = options;
    let pool = cli::number(USAGE, "--pool", pool.unwrap_or(0));
    match pools.unwrap_or(1) {
        1 => cli::print(sealed::show(pool)),
        pools => {
            let header = "pool,draft_id,colors,lands,winrate,cards,player";
            cli::write_rows(header, pool, pools, data::pools(), sealed::row);
        }
    }
}
