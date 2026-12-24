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
| `crates/draft-cli` | TRK の実測パック、相手Bot、完成デッキ評価の最大化ピック、デッキ構築、マナ足切り |
| `scripts/pick.py` | LLM で席0をピック |
| `scripts/judge.py` | LLM で2デッキを比較 |
| `scripts/*` その他 | 上記の補助と同梱データの再生成 |
| `data/trk` | 同梱データと検証記録 |

`draft-core` は `Draft::pack(seat)` で現在の候補を読み、8席分の選択位置を `advance` に渡します。全員の位置を確認してから更新し、席順にカードIDを返します。選択後は末尾カードが空いた位置に移動します。

## Star Trek (TRK) の実測パック

```sh
# seed 42 で8席×3ラウンド分の開封内容を表示
target/release/draft-cli trk 42
# 全席Botで1万卓を進行し速度を測定。policy は alsa-color（既定）、alsa、first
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

`data/trk/alsa.tsv` は辞書順にカード名、平均最終目撃手番、観測数、MTGJSONの色（WUBRGを下位ビット）、混成フラグを収録します。

## 完成デッキの評価を最大化するピック

```sh
# seed 42で席0を42ピック。各手の推定値と構築した40枚を表示
target/release/draft-cli trk-max 42
# seed 0から連続1,000卓で alsa-color と比較。既定方式は仮想卓をサンプルしません
target/release/draft-cli trk-max-eval 0 1000
# 任意の1手。取得済みID | パック内ID。初手は左側が空
echo '| 260 142 57 283 221 304 329 103 40 183 26 56 52 41' | target/release/draft-cli trk-max-pick 42
```

IDは [cards.txt](data/trk/cards.txt) の0始まり。`trk-max-pick` は1手ごとに1行送ると、選んだ card_id、0始まりの index、パック順の projections をJSONで返します。取得済み0〜41枚、パックは14−取得枚数%14枚。末尾にサンプル数1〜128（既定8）を指定できます。

### 既定の個別評価（individual）

- 他7席は alsa-color。席0は、実績勝敗から逆算した共通のカード係数を、ピックと最終構築の両方で使います。色は採用可能かの判定だけに使い、タッチなしの10色ペアを比較します。
- 各手で候補を加え、残りの実測パックから得られる上位23枚の合計係数の期待値を求めます。単発JSONの `projections` は切片込みの期待対数オッズです。同点ではALSAが小さい方を選びます。サンプル数の指定は無視します。
- 最終構築は非土地23枚と基本土地17枚。色・戦略・シナジー・マナカーブの加減点やT4の足切りはありません。`estimate` は完成デッキのモデル予測勝率、`mana` は構築後の参考値です。[学習データ・計算式・検証結果](data/trk/individual.md)

### 従来方式（--search curve）

- 他7席は alsa-color。現在の手と取得済みプールだけを使い、各候補を1枚ずつ仮に取ります。将来の供給は別の仮想卓で各色ペアに固定してピックした残り手順で近似します。実際の卓の未来や他席の手札は参照しません。
- 各仮想卓で10色ペアを比較し、各卓の最高評価の平均を最大化します。同点はALSAが小さい方を選びます。`curve` はカード評価順から23枚を選び、控えとの1枚交換で改善が止まるまで最適化します。パックの各候補について、採用しない場合と23枚のいずれかに替える場合を比較します。
- 評価には色、戦略成立フラグ、主戦略での個別評価の平均値と[T4累計マナの不足分に対する減点](data/trk/curve_penalty.md)を使います。特殊土地は構築対象外です。
- 最後に全色ペアで23枚の1枚交換を改善が止まるまで繰り返し、重いカードを軽いカードに替えた予備案も作ります。基本土地17枚を追加し、評価順にT4までの累計使用マナを確認します（先後各2,000回、seed 42、平均6.5以上）。不成立なら明示して終了します。
- 探索と採点が同じ評価式なので、実戦での改善幅は未検証です。

### ピック探索の切り替え

各 `trk-max` 系コマンドで seed の前に `--search legacy|ranked|swap|local|curve|prior|empirical|individual` を指定できます。無指定は `individual` です。`local` は同じ交換探索で、完成時の足切りだけを使います。全方式で超過マナを廃止し、`legacy` と `ranked` は同じ挙動です。単発JSONの基本キーは共通です。評価値の単位は方式により異なります。[旧方式の比較](data/trk/projection_benchmark.md)と[事前計算の仕様](data/trk/curve_benchmark.md)も参照できます。

```sh
target/release/draft-cli trk-max --search swap 42 8
target/release/draft-cli trk-max-compare --search local 0 1000 8 > local.csv
```

### 上位23枚の合計期待値（empirical）

```sh
target/release/draft-cli trk-max --search empirical 42
echo '| 260 142 57 283 221 304 329 103 40 183 26 56 52 41' | target/release/draft-cli trk-max-pick --search empirical 42
target/release/draft-cli trk-max-compare --search empirical 0 200
```

実測ドラフトから、残り手番で各評価閾値を満たす枚数の分布を事前計算。取得済みと今回の候補はレアリティ不問、将来分はコモン・アンコモンのみ。10色ペアそれぞれで基本評価と13戦略の点数を比較し、上位23枚の合計期待値が最大の候補を取ります。仮想卓は生成せず samples は無視します。実際の卓の配布・相手Botには seed を使います。

単発JSONの projections は0〜115点。選択した候補の pair と plan、候補を追加しなかった場合の全組み合わせの最高点からの増分 gain も返します。以下の値は選択した色・戦略を固定した推定です。

| キー | 内容 |
|---|---|
| expected_23rd | 候補追加後の23枚目の期待点（不足は0） |
| p_strict_upgrade | 候補が追加前の23枚目を厳密に上回る確率。同点採用を含まない |
| p_4_ge_5 | 追加後に4点以上が5枚以上になる確率 |
| p_2_5_ge_23 | 追加後に2.5点以上が23枚以上になる確率 |

戦略成立を仮定した素点の比較で、色の偏りが確認されています。完成時は従来の curve と共通の構築・評価を使います。[計算方法、再生成、比較結果](data/trk/empirical.md)

### 取得確率からの仮デッキ構築（実験用 prior）

```sh
target/release/draft-cli trk-max --search prior 42
echo '| 260 142 57 283 221 304 329 103 40 183 26 56 52 41' | target/release/draft-cli trk-max-pick --search prior 42
target/release/draft-cli trk-max-compare --search prior 0 20
```

- 仮想卓を生成しない。seed は実際の卓にのみ使用し、samples は無視する。単独の手の入力でも、取得順から各手の低予算の初期解を復元する。連続入力ではその結果を再利用する。
- 各色ペアで非土地23枚を探索する。取得済みと今回の候補は全レアリティで無料、不採用可。将来分はコモンとアンコモンのみ。基本土地17枚、タッチ・特殊土地なし。将来分は残り手数以内で、同名の固定上限は置かない。
- [集計スクリプト](scripts/trk_supply.py)は、指定版17Lands TRK PremierDraft の完全な36,403ドラフトを利用する。各手で提示された対象カードのうち色別の基本点が最大のものを1枚数える（同点はALSA、ID順）。一周後は先に選んだ分を元の枚数から差し引いた範囲で数える。実際の他席の応答は再現できず、これは固定した選択方針での推定値。
- [supply.txt](data/trk/supply.txt) は先頭がドラフト数、次の420行がモデルの色順×42手。各行は予算5個と ID:累積コスト の列。同一IDのk番目は、現在の手を除いた残りで追加k枚以上を取得した比率 p に対する round(−1000 ln p)。未観測は供給なし。各履歴で残りの評価上位最大23枚の累積コスト合計を求め、5・25・50・75・95パーセンタイルを予算とする。
- 前の手や低予算の解を現在の費用で再計算し、空きは低コスト順に補う。控えとの1枚交換を改善が止まるまで反復。候補を追加した後も交換を続ける。採点は curve と共通。23枚未満は空き枠の点数を0、マナ計算上は3マナとする。完成時には実際に取ったカードだけを使い、従来の色マナ検査を行う。
- 各候補について、5予算の評価を15%、22.5%、25%、22.5%、15%で加重平均し、その平均が最大の色ペアを採用する。重みは各分位の中点で区切った区間幅。単発JSONには選択した候補の pair、各予算の levels と非土地枚数 sizes が加わる。予算分位は完成評価の分位や実現確率を保証しない。カード間の競合、卓の色の流れは未補正で、平均は比較用の近似値。
- 再生成は import_trk.py、trk_cards.py、カード評価更新後の export_pick.py を済ませ、`python3 scripts/trk_supply.py` を実行して再ビルドする。提示件数は data/cache/presentations.json に別途出力する。

#### 同じ初期配布での動作確認

Windows GNU release（LTO無効）、seed 0〜19。比較用の完成評価は両方式とも同じモデル。処理時間は1卓の中央値で環境依存。

| 方式 | 構築成功 | 平均完成評価 | 平均T4 | 時間 |
|---|---:|---:|---:|---:|
| curve（8卓） | 20/20 | 65.13% | 7.669 | 0.252秒 |
| prior | 20/20 | 62.83% | 7.633 | 1.880秒 |

prior は20卓中16卓が赤緑で、curve を上回ったのは1卓。実戦勝率や予算ごとの予測精度は未検証。この比較時の既定は curve。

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
| `deck.tsv` | `python3 scripts/trk_deck.py` |
| `archetypes.tsv` | `python3 scripts/archetypes.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz` |
| `type_reviews.md` | `python3 scripts/type_review.py` |
| `pick_cards.txt`（`pick_model.txt`） | `python3 scripts/export_pick.py [--premier data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz]`（係数の再推定は NumPy が必要） |
| `review_benchmark.md` の数値 | `python3 scripts/benchmark_reviews.py <PremierDraftCombined> <TradDraft>` |

カード評価を更新したら `export_pick.py` のあと再ビルドしてください。
