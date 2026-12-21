# CLAUDE.md

プロジェクトの説明とコマンドは README.md を参照。

## 実装時のルール

- テストは実装者が実装時に自分で実行し、結果を確認してからコミットする。
  - `cargo fmt --all -- --check`、`cargo clippy --workspace --all-targets --locked -- -D warnings`、`cargo test --workspace --locked`、`python3 -m unittest discover -s scripts`
  - 変更した機能は実際にコマンドを実行して出力を確認する。
- テストの追加は最低限に留める。中核の不変条件や壊れやすい入出力に限り、検証用の一時的なテストはコミットしない。
- 既定に採用しない実験機能は、検証記録（data/trk/*.md）を残してコードを削除する。使われない実装・オプション・データを溜めない。
