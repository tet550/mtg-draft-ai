//! 最高デッキのコマンド。引数と出力は scripts/best_deck.py と同じ。

use std::collections::BTreeMap;
use std::io::Write;
use std::process::exit;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc;
use std::thread;

const USAGE: &str = "使い方: best-deck [--table N] [--tables N]

最高デッキ: 17Lands の実際のドラフトの卓で、席0（17Lands の利用者）が取れたカードから組める最も推定勝率の高いデッキを探す。

  --table N   卓の番号（packs.csv.gz の行の位置、0から数える）。既定は0
  --tables N  卓の数。2以上なら --table からの各卓の結果を CSV で標準出力に書く
";

fn fail(message: &str) -> ! {
    eprint!("{USAGE}");
    eprintln!("エラー: {message}");
    exit(2);
}

fn main() {
    let (mut table, mut tables) = (0i64, 1i64);
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        let (name, inline) = match arg.split_once('=') {
            Some((name, value)) => (name.to_string(), Some(value.to_string())),
            None => (arg.clone(), None),
        };
        match name.as_str() {
            "-h" | "--help" => {
                print!("{USAGE}");
                return;
            }
            "--table" | "--tables" => {
                let value = inline.or_else(|| args.next());
                let Some(n) = value.and_then(|v| v.trim().parse().ok()) else {
                    fail(&format!("{name} には整数を渡してください"));
                };
                if name == "--table" {
                    table = n;
                } else {
                    tables = n;
                }
            }
            _ => fail(&format!("不明な引数です: {arg}")),
        }
    }
    let Ok(table) = usize::try_from(table) else {
        fail("--table には0以上の整数を渡してください");
    };
    if tables == 1 {
        match best_deck::show(table) {
            Ok(text) => println!("{text}"),
            Err(error) => {
                eprintln!("{error}");
                exit(1);
            }
        }
        return;
    }
    let end = best_deck::data::tables().min(table.saturating_add(tables.max(0) as usize));
    write_tables(table, end.saturating_sub(table));
}

/// 卓 start からの tables 個の結果を CSV で書く。卓は CPU の数だけ並列に解き、卓の順に書く。
fn write_tables(start: usize, tables: usize) {
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    writeln!(out, "table,draft_id,colors,lands,winrate,cards").unwrap();
    best_deck::data::data(); // 並列に解く前に読んでおく
    let workers = thread::available_parallelism()
        .map_or(1, |n| n.get())
        .min(tables);
    let next = AtomicUsize::new(0);
    let (sender, receiver) = mpsc::channel();
    thread::scope(|scope| {
        for _ in 0..workers {
            let (sender, next) = (sender.clone(), &next);
            scope.spawn(move || {
                loop {
                    let k = next.fetch_add(1, Ordering::Relaxed);
                    if k >= tables || sender.send((k, best_deck::row(start + k))).is_err() {
                        break;
                    }
                }
            });
        }
        drop(sender);
        let (mut pending, mut written) = (BTreeMap::new(), 0);
        for (k, result) in receiver {
            pending.insert(k, result);
            while let Some(result) = pending.remove(&written) {
                match result {
                    Ok(line) => writeln!(out, "{line}").unwrap(),
                    Err(error) => {
                        out.flush().unwrap();
                        eprintln!("{error}");
                        exit(1);
                    }
                }
                written += 1;
            }
        }
    });
    out.flush().unwrap();
}
