//! コマンド（best-deck、pick、sealed）に共通の処理。

use std::collections::BTreeMap;
use std::io::Write;
use std::process::exit;
use std::sync::atomic::{AtomicUsize, Ordering};
use std::sync::mpsc;
use std::thread;

/// 使い方とエラーを表示して終わる。
pub fn fail(usage: &str, message: &str) -> ! {
    eprint!("{usage}");
    eprintln!("エラー: {message}");
    exit(2);
}

/// 「--名前 整数」「--名前=整数」の引数を読み、値を options に入れる。「--」で始まらない引数を返す。
pub fn arguments(usage: &str, options: &mut [(&str, Option<i64>)]) -> Vec<String> {
    let mut files = Vec::new();
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "-h" || arg == "--help" {
            print!("{usage}");
            exit(0);
        }
        if !arg.starts_with("--") {
            files.push(arg);
            continue;
        }
        let (name, inline) = match arg.split_once('=') {
            Some((name, value)) => (name, Some(value.to_string())),
            None => (arg.as_str(), None),
        };
        let Some((_, slot)) = options.iter_mut().find(|(option, _)| *option == name) else {
            fail(usage, &format!("不明な引数です: {arg}"));
        };
        match inline
            .or_else(|| args.next())
            .and_then(|v| v.trim().parse().ok())
        {
            Some(n) => *slot = Some(n),
            None => fail(usage, &format!("{name} には整数を渡してください")),
        }
    }
    files
}

/// 卓かプールの番号の引数 name の値。
pub fn number(usage: &str, name: &str, n: i64) -> usize {
    let bad = || format!("{name} には0以上の整数を渡してください");
    usize::try_from(n).unwrap_or_else(|_| fail(usage, &bad()))
}

/// 結果を表示する。
pub fn print(result: Result<String, String>) {
    match result {
        Ok(text) => println!("{text}"),
        Err(error) => {
            eprintln!("{error}");
            exit(1);
        }
    }
}

/// 番号 start からの count 個（番号が total になる手前まで）の卓かプールの結果を CSV で書く。CPU の数だけ並列に解き、
/// 番号の順に書く。
pub fn write_rows(
    header: &str,
    start: usize,
    count: i64,
    total: usize,
    row: impl Fn(usize) -> Result<String, String> + Sync,
) {
    let count = total.saturating_sub(start).min(count.max(0) as usize);
    let mut out = std::io::BufWriter::new(std::io::stdout().lock());
    writeln!(out, "{header}").unwrap();
    crate::data::data(); // 並列に解く前に読んでおく
    let workers = thread::available_parallelism()
        .map_or(1, |n| n.get())
        .min(count);
    let next = AtomicUsize::new(0);
    let (sender, receiver) = mpsc::channel();
    thread::scope(|scope| {
        for _ in 0..workers {
            let (sender, next, row) = (sender.clone(), &next, &row);
            scope.spawn(move || {
                loop {
                    let k = next.fetch_add(1, Ordering::Relaxed);
                    if k >= count || sender.send((k, row(start + k))).is_err() {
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
