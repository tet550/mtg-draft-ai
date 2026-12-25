# mtg-draft-ai
MTG Arena draft AI for simulating draft pods, evaluating picks and building Limited decks using 17Lands data.

## 開発環境

Rust 2024 edition の Cargo workspace。外部クレートや API キーは不要です。LLM 連携とデータ再生成には Python 3.11 以降を使います。

Windows では [rustup](https://rustup.rs/) を使い、MSVC 用の C++ ビルドツールと Windows SDK をインストールします。インストール後に新しい PowerShell を開いてください。

```sh
git clone https://github.com/tet550/mtg-draft-ai.git
cd mtg-draft-ai
rustup toolchain install stable --profile minimal --component rustfmt,clippy
cargo build --release --locked
```

## 開発ルール

- テストは実装時に実装者が自分で実行し、結果を確認してからコミットします。
- テストの追加は最低限に留めます。中核の不変条件や壊れやすい入出力の確認に限り、検証用の一時的なテストは残しません。
- 実験的な機能は既定に採用しない場合、検証記録を残してコードを削除します。履歴は Git で参照します。

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
python3 -m unittest discover -s scripts
```

`JudgeTest` はカードキャッシュ（`python3 scripts/trk_cards.py`）とリリースビルドがない場合はスキップされます。

## 構成

| 場所 | 役割 |
|---|---|
| `crates/draft-core` | 8席、3パック、毎手1枚取りの進行。席番号は左方向に増加し、パス方向は左・右・左 |
| `crates/draft-cli` | TRK の実測パック、相手Bot、完成デッキ評価の最大化ピック、取り得る最高デッキ、デッキ構築、マナ足切り |
| `scripts/pick.py` | LLM で席0をピック |
| `scripts/judge.py` | LLM で2デッキを比較 |
| `scripts/*` その他 | 上記の補助と同梱データの再生成 |
| `data/trk` | 同梱データと検証記録 |

`draft-core` は `Draft::pack(seat)` で現在の候補を読み、8席分の選択位置を `advance` に渡します。全員の位置を確認してから更新し、席順にカードIDを返します。選択後は末尾カードが空いた位置に移動します。

## Star Trek (TRK) の実測パック

```sh
# seed 42 で8席×3ラウンド分の開封内容を表示
target/release/draft-cli trk 42
# 全席Botで1万卓を進行し速度を測定。policy は alsa-color（既定）、alsa、first、rate
target/release/draft-cli trk-bot 42 10000 alsa-color
```

24パックをそれぞれ独立に復元抽出します。同じパックが複数回出る場合があります。パック内の組み合わせと枚数を維持し、表示順をシャッフルします。元の卓の再現は対象外です。

Data from [17Lands.com](https://www.17lands.com/public_datasets), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
[TRK PremierDraftCombined](https://data.17landscapes.com/analysis_data/draft_data/draft_data_public.TRK.PremierDraftCombined.csv.gz) の2026-12-08更新版を加工しました。

- PremierDraft のみ。各ラウンドの pick_number=0 で pack_card_ 列の合計が14枚の行を抽出。109,305件。
- `data/trk/cards.txt` の先頭行をID 0とする341件の名前辞書。`data/trk/packs.bin` はヘッダーなし、1件につきリトルエンディアンの u16 が14個。

### 相手Bot

- `first` は先頭を取得します。
- `alsa` は各候補の重みを `exp(-0.8 × (ALSA - 1))` として抽選します。
- `alsa-color`（既定）は取得済みカードから色ごとに `max(1, round(10 - ALSA))` 相当の点を累積し、多色は分配します。抽選時の補正対象は単色のみ。8枚取得後に補正上限に達し、主色は最大60/16倍、副色は最大45/16倍、他色は最小3/16倍です。[検証記録](data/trk/color_benchmark.md)
- `rate` はラウンド内の手番で `pick_rates.tsv` の取得率が最も高いカードを取ります。空欄は直前の手番の値を使います。同率はALSA、次にIDが小さい方。抽選せず、色も見ません。

`data/trk/alsa.tsv` は辞書順にカード名、平均最終目撃手番、観測数、MTGJSONの色（WUBRGを下位ビット）、混成フラグを収録します。

`data/trk/pick_rates.tsv` は17Landsの PremierDraft 利用者が各カードを取った確率です。1行目は見出しで、以降は辞書順。`seen` はそのカードがパックにあった選択回数（複数枚でも1回）、`taken` は取った回数、`rate` は `taken / seen`、`lift` は残りカードから1枚を一様に選ぶ場合の期待取得数に対する比です。`p1`〜`p14` はラウンド内の手番別の取得率で、観測30回未満は空欄です。

## 完成デッキの評価を最大化するピック

```sh
# seed 42で席0を42ピック。各手の推定値と構築した40枚を表示
target/release/draft-cli trk-max 42
# seed 0から連続1,000卓で alsa-color と比較。将来の候補を8通りサンプル
target/release/draft-cli trk-max-eval 0 1000 8
# 任意の1手。取得済みID | パック内ID。初手は左側が空
echo '| 260 142 57 283 221 304 329 103 40 183 26 56 52 41' | target/release/draft-cli trk-max-pick 42
```

IDは [cards.txt](data/trk/cards.txt) の0始まり。`trk-max-pick` は1手ごとに1行送ると、選んだ card_id、0始まりの index、パック順の projections をJSONで返します。取得済み0〜41枚、パックは14−取得枚数%14枚。末尾にサンプル数1〜128（既定8）を指定できます。

- 他7席は alsa-color。現在の手と取得済みプールだけを使い、各候補を1枚ずつ仮に取ります。将来の供給は別の仮想卓で各色ペアに固定してピックした残り手順で近似します。実際の卓の未来や他席の手札は参照しません。
- 各仮想卓で10色ペアを比較し、各卓の最高評価の平均を最大化します。同点はALSAが小さい方を選びます。既定の `curve` はカード評価順から23枚を選び、控えとの1枚交換で改善が止まるまで最適化します。パックの各候補について、採用しない場合と23枚のいずれかに替える場合を比較します。
- 評価には色、戦略成立フラグ、主戦略での個別評価の平均値と[T4累計マナの不足分に対する減点](data/trk/curve_penalty.md)を使います。特殊土地は構築対象外です。
- 最後に全色ペアで23枚の1枚交換を改善が止まるまで繰り返し、重いカードを軽いカードに替えた予備案も作ります。基本土地17枚を追加し、評価順にT4までの累計使用マナを確認します（先後各2,000回、seed 42、平均6.5以上）。不成立なら明示して終了します。
- 探索と採点が同じ評価式なので、実戦での改善幅は未検証です。

### ピック探索の切り替え

各 `trk-max` 系コマンドで seed の前に `--search legacy|ranked|swap|local|curve` を指定できます。無指定は `curve` です。`local` は同じ交換探索で、完成時の足切りだけを使います。全方式で超過マナを廃止し、`legacy` と `ranked` は同じ挙動です。出力JSONの形式は共通です。[旧方式の比較](data/trk/projection_benchmark.md)と[事前計算の仕様](data/trk/curve_benchmark.md)も参照できます。

```sh
target/release/draft-cli trk-max --search swap 42 8
target/release/draft-cli trk-max-compare --search local 0 1000 8 > local.csv
```

## 席0が取り得る最高デッキ

```sh
# seed 42で席0の42手と最高デッキを表示。* はデッキに使うカード
target/release/draft-cli trk-best 42
# seed 0から連続200卓。列は seed,value,pair,plan,mana,micros
target/release/draft-cli trk-best-csv 0 200 > best.csv
```

他7席を `rate` に固定し、席0が全パックの中身と他席の手を知っている場合に、毎手1枚ずつ取って作れる最高評価のデッキを探します。ピック方針の精度の上限の目安です。評価式とマナ足切りは `trk-max` 既定の curve と同じです。

- 他席は記憶を持たないので、席0の選択で変わるのは8手後に戻るパックだけです。各ラウンド1〜6手目のパックからは初回と8手後に1枚ずつ、7・8手目のパックからは1枚を取れます。デッキに使わない手は色ペアの評価順で最上位を取ります。
- 色ペアと主戦略ごとの動的計画法、1枚交換、上位候補の焼きなましで探します。厳密解ではないので結果は真の最大値以下です。seed 0〜199で乱数だけを変えた2通りでは、試した全設定の最高値を400卓中5卓で下回り、差は最大0.13ptでした。1卓は4コアで約0.5秒です。[検証記録](data/trk/best_deck.md)
- `value` は推定勝率、`mana` は色込みT4。足切りを通るデッキがない卓は `value` が −1 です。

## LLM で席0をピックする

```sh
# カード情報を MTGJSON から取得（curl が必要。data/cache に保存し Git 管理外）
python3 scripts/trk_cards.py
# API不要。席0が先頭を選択し、他席は既定のBotで進行
python3 scripts/pick.py --mock --seed 42 --picks 42
# Chat Completions 互換の接続先とモデル名を明示
python3 scripts/pick.py --endpoint http://127.0.0.1:8000/v1/chat/completions --model YOUR_MODEL --seed 42 --picks 1
```

- 外部接続は HTTPS のみ（ローカルは HTTP 可）。Bearer 認証が必要な場合だけ環境変数 DRAFT_API_KEY を設定してください。リダイレクトと自動再試行は行いません。
- 既定は1手。最大42手で各手1リクエストです。`--log runs/trial.jsonl` で候補ID、選択、根拠、次の方針を記録します。既存ログは上書きしません。
- 送信内容は判断指針、手番、席0の候補と取得済みカードの情報（rarity を含む）、前回の方針です。カードキャッシュがあれば `structure` として候補・取得済みカードのタイプ別事前値（`pack_values`、`pool_values`）、色ペアごとの戦略合致率、[17Lands による色別補正](data/trk/type_reviews.md)（`color_reviews`）を渡します。
- 応答例は `{"card_id":41,"reason":"色マナを補う","plan":"青の軽量札を優先"}`。不正なJSON、候補外のID、空の説明、HTTPエラーでは停止します。
- 他7席の方針は `--bots alsa-color`（既定）、`--bots alsa`、`--bots first`。

Rust CLI の `trk-agent <seed> [policy]` は席0の候補ID配列を1行ずつ出し、標準入力から選択IDを1行ずつ受け取ります。EOF で途中終了できます。

## LLM で2デッキを比較する

```sh
# 全席 alsa-color で進めた席0（0〜7）の、ALSA基準と補正後のデッキリストを表示
target/release/draft-cli trk-deck 42 0
# 同一プールの2デッキを比較する入力を作成（外部通信なし）
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --trials 100000
# 任意の2デッキ（各行は枚数、空白、英語カード名。メイン40枚のみ）
python3 scripts/judge.py a.txt b.txt --endpoint URL --model NAME
```

1. 先後各2万回（`--trials`）、seed 42でT1〜T4の累計使用マナを `trk-tempo` で測ります。先後の平均が6.5未満なら `curve_rejected` で終了します。基本土地1〜2種類に対応。`--min-mana` で閾値を変更でき、特殊土地などで `--no-tempo` を指定すると未検査で進めます。
2. 各デッキを単独で分類し、13戦略から主戦略 `archetype`（該当なしはnull）と構築方針 `posture`（pressure / balanced / attrition）を選びます。`fit` は各戦略の供給と報酬の充足率をそれぞれ100%で打ち切った調和平均です。分類段階ではカードの事前値を伏せます。
3. 分類後に `card_values` として各非土地の採用枚数、選んだ posture と戦略の[タイプ別事前値](data/trk/type_values.tsv)、[色別補正](data/trk/type_reviews.tsv)を渡し、両方の順序で比較させます。

`--endpoint URL --model NAME` 指定時は分類2回と比較2回（同一リストなら分類1回）を送信します。`verdict` は A、B、tie、unknown、inconsistent（順序で判定不一致）。判定はモデルの選好で、勝率ではありません。

オフラインで代行する場合は、最初の出力の `classification_system` と `classification.A` / `classification.B` で個別に分類し、A・Bをキーにした JSON を `--plans` に渡します。その出力の `system`、`original`、`swapped` で比較回答2件を作り、配列にして `--reports` に渡します。

```sh
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --trials 10000 --plans examples/trk42-plans.json --reports examples/trk42-reports.json
```

### タイプ別事前値と色別補正

[type_values.tsv](data/trk/type_values.tsv) は非土地300枚に速攻・中速・消耗戦の3値を付けた暫定評価です。0は通常採用困難、2は穴埋め、3は標準、4は優先、5は最上位。0.5刻みで、勝率からの換算ではありません。戦略別に理由付きの行があり、一致しなければ `all` 行を使います。

[type_reviews.tsv](data/trk/type_reviews.tsv) は17Landsの観測による色・戦略別の置換値です。デッキの基本土地が2種類ならその色ペアの行を使います。編集後は `python3 scripts/type_review.py` で統計条件を検証し、[記録](data/trk/type_reviews.md)を再生成します。

## 同梱データの再生成

通常のビルドと実行には不要です。17Lands のファイルはハッシュを照合し、配布元の更新で異なる場合は停止します。

| 生成物 | コマンド |
|---|---|
| `cards.txt`、`packs.bin` | `python3 scripts/import_trk.py`（初回は元CSVを data/raw に保存） |
| `data/cache/trk_cards.json` | `python3 scripts/trk_cards.py` |
| `alsa.tsv` | `python3 scripts/trk_alsa.py` |
| `pick_rates.tsv` | `python3 scripts/trk_pick_rate.py` |
| `deck.tsv` | `python3 scripts/trk_deck.py` |
| `archetypes.tsv` | `python3 scripts/archetypes.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz` |
| `type_reviews.md` | `python3 scripts/type_review.py` |
| `pick_cards.txt`（`pick_model.txt`） | `python3 scripts/export_pick.py [--premier data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz]`（係数の再推定は NumPy が必要） |
| `review_benchmark.md` の数値 | `python3 scripts/benchmark_reviews.py <PremierDraftCombined> <TradDraft>` |

カード評価を更新したら `export_pick.py` のあと再ビルドしてください。
