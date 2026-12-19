# mtg-draft-ai
MTG Arena draft AI for simulating draft pods, evaluating picks and building Limited decks using 17Lands data.

## 開発環境

Rust 2024 edition の Cargo workspace。外部クレートや API キーは不要です。

Windows では [rustup](https://rustup.rs/) を使い、MSVC 用の C++ ビルドツールと Windows SDK をインストールします。インストール後に新しい PowerShell を開いてください。既にクローン済みならリポジトリのルートから始めます。

```powershell
git clone https://github.com/tet550/mtg-draft-ai.git
cd mtg-draft-ai
rustup toolchain install stable --profile minimal --component rustfmt,clippy
cargo test --workspace --locked
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo run --release --locked -p draft-cli -- 1000000
```

## 現時点で動くもの

- `draft-core` は8席、3パック、毎手1枚取りの進行を担当します。パック枚数はコンパイル時に指定します。席番号は左方向に増加し、パス方向は左・右・左です。
- `Draft::pack(seat)` で現在の候補を読み、8席分の選択位置を `advance` に渡します。全員の位置を確認してから更新し、席順にカードIDを返します。取得履歴は呼び出し側が保存します。選択後は末尾カードが空いた位置に移動します。
- `draft-cli` は合成した24パックを毎卓コピーし、全席が先頭を選ぶ42手をシングルスレッドで繰り返します。引数は卓数で、省略時は1万卓です。表示する pods/s は進行処理の目安です。比較時は同一マシンで rustc -V と複数回の結果を記録してください。

17Lands の読み込み、実際の封入率、Bot、LLM、デッキ構築は今後の実装対象です。
