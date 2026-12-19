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

## Star Trek (TRK) の実測パック

```sh
# seed 42 で8席×3ラウンド分の開封内容を表示
cargo run --release --locked -p draft-cli -- trk 42
# 同じシードから10万卓を生成し、先頭ピックで最後まで進行
cargo run --release --locked -p draft-cli -- trk 42 100000
```

24パックをそれぞれ独立に復元抽出します。同じパックが複数回出る場合があります。パック内の組み合わせと枚数を維持し、CSV列順の影響を避けるため表示順をシャッフルします。同一バージョン・同一シードなら先頭卓は両コマンドで同じです。元の卓の再現、Botによるカード評価、デッキ構築は対象外です。

### 出典と再生成

Data from [17Lands.com](https://www.17lands.com/public_datasets), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
[TRK PremierDraftCombined](https://data.17landscapes.com/analysis_data/draft_data/draft_data_public.TRK.PremierDraftCombined.csv.gz) の2026-12-08更新版を加工しました。

- TRK の PremierDraft のみ。ContenderDraft を除き、各ラウンドの pick_number=0 で pack_card_ 列の合計が14枚の行を抽出。109,305件。カード順はCSVの列順で、各カードの枚数を保持します。
- data/trk/cards.txt の先頭行をID 0とする341件の名前辞書。data/trk/packs.bin はヘッダーなし、1件につきリトルエンディアンの u16 が14個。IDはこの辞書専用です。
- 通常のビルドでは同梱データを使用します。再生成する場合のみ Python 3.11 以降で `python3 scripts/import_trk.py` を実行してください。初回は元CSVの圧縮ファイルを data/raw に保存します。配布元が更新されてハッシュが異なる際は停止します。
