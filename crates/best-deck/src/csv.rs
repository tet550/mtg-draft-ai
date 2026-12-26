//! CSV の行の読み取り（ライブラリとビルドスクリプトで使う）。

use std::borrow::Cow;

/// CSV の1行のフィールド。引用符で囲んだフィールド（中の "" は " 1文字）に対応する。
pub fn fields(line: &str) -> Vec<Cow<'_, str>> {
    if !line.contains('"') {
        return line.split(',').map(Cow::Borrowed).collect();
    }
    let mut out = Vec::new();
    let mut field = String::new();
    let mut quoted = false;
    let mut chars = line.chars().peekable();
    while let Some(c) = chars.next() {
        match (c, quoted) {
            ('"', true) if chars.peek() == Some(&'"') => {
                field.push('"');
                chars.next();
            }
            ('"', _) => quoted = !quoted,
            (',', false) => out.push(Cow::Owned(std::mem::take(&mut field))),
            _ => field.push(c),
        }
    }
    out.push(Cow::Owned(field));
    out
}

pub fn column(header: &[Cow<str>], name: &str, file: &str) -> Result<usize, String> {
    header
        .iter()
        .position(|h| h == name)
        .ok_or(format!("{file} に {name} の列がありません"))
}
