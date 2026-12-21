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

24パックをそれぞれ独立に復元抽出します。同じパックが複数回出る場合があります。パック内の組み合わせと枚数を維持し、CSV列順の影響を避けるため表示順をシャッフルします。同一バージョン・同一シードなら先頭卓は両コマンドで同じです。元の卓の再現は対象外です。

### 出典と再生成

Data from [17Lands.com](https://www.17lands.com/public_datasets), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
[TRK PremierDraftCombined](https://data.17landscapes.com/analysis_data/draft_data/draft_data_public.TRK.PremierDraftCombined.csv.gz) の2026-12-08更新版を加工しました。

- TRK の PremierDraft のみ。ContenderDraft を除き、各ラウンドの pick_number=0 で pack_card_ 列の合計が14枚の行を抽出。109,305件。カード順はCSVの列順で、各カードの枚数を保持します。
- data/trk/cards.txt の先頭行をID 0とする341件の名前辞書。data/trk/packs.bin はヘッダーなし、1件につきリトルエンディアンの u16 が14個。IDはこの辞書専用です。
- 通常のビルドでは同梱データを使用します。再生成する場合のみ Python 3.11 以降で `python3 scripts/import_trk.py` を実行してください。初回は元CSVの圧縮ファイルを data/raw に保存します。配布元が更新されてハッシュが異なる際は停止します。

## TRK のピックBot

8席を同じ方針で進めて速度を測定します。パック抽選と各席の乱数は独立です。

```sh
cargo run --release --locked -p draft-cli -- trk-bot 42 10000 alsa-color
```

- `first` は先頭を取得します。
- `alsa` は各候補の重みを `exp(-0.8 × (ALSA - 1))` として抽選します。起動時に100万倍して整数に丸めます。
- `alsa-color`（既定）は取得済みカードから色ごとに `max(1, round(10 - ALSA))` 相当の点を累積し、多色は分配します。抽選時の補正対象は単色のみ。初手は等倍で、8枚取得後に補正上限が従来の13/14に達します。主色は最大60/16倍、副色は最大45/16倍、他色は最小3/16倍です。副色未定なら他色の減点を保留します。多色・混成・無色の抽選にはALSAの基本重みを使います。土地の供給色やシナジーは考慮しません。[一周率と色分布の検証](data/trk/color_benchmark.md)

`data/trk/alsa.tsv` は辞書順にカード名、平均最終目撃手番、観測数、MTGJSONの色（WUBRGを下位ビットから格納）、混成フラグを収録します。上記17Landsデータで14手揃う109,273ラウンドを集計し、32ラウンドを除外しました。各席から見た同じパックの1〜6手目と9〜14手目を照合し、戻った枚数だけ後の手番で数えます。サイトの表示値とは期間や対象が異なる場合があります。再生成は `python3 scripts/import_trk.py`、`python3 scripts/trk_cards.py`、`python3 scripts/trk_alsa.py` の順です。

## 完成デッキの評価を最大化するピック（TRK）

```sh
cargo build --release --locked
# seed 42で席0を42ピック。各手の推定値と構築した40枚を表示
target/release/draft-cli trk-max 42
# seed 0から連続1,000卓。将来の候補を8通りサンプル
target/release/draft-cli trk-max-eval 0 1000 8
# 任意の1手。取得済みID | パック内ID。初手は左側が空
echo '| 260 142 57 283 221 304 329 103 40 183 26 56 52 41' | target/release/draft-cli trk-max-pick 42
```

IDは [cards.txt](data/trk/cards.txt) の0始まり。1手ごとに1行送ると、選んだcard_id、0始まりのindex、パック順のprojectionsをJSONで返します。取得済み0〜41枚、パックは14−取得枚数%14枚。全コマンドの末尾にサンプル数1〜128（既定8）を指定できます。

- 7席はalsa-color。現在の手と取得済みプールだけを使い、各候補を1枚ずつ仮に取ります。将来の供給は別の仮想卓で各色ペアに固定してピックした残り手順で近似します。各手で同一の仮想卓群を全候補に共用します。実際の卓の未来や他席の手札は参照しません。
- 各仮想卓で10色ペアを比較。基本評価上位23枚を起点に候補を最後の1枚と入れ替える場合と採用しない場合を比較します。不足枠は0点。各卓の最高評価の平均を最大化し、同点はALSAが小さい方を選びます。将来の色選択に楽観的な近似で、全手順の大域的最適解は保証しません。
- 評価は[デッキ単位の検証](data/trk/review_benchmark.md)の中速列・補正後・係数固定。色、戦略成立フラグ、主戦略での個別補正後の平均値を使います。外部LLMやコンボのシミュレーションは使いません。特殊土地は構築対象外です。
- 最後に全色ペアで23枚の1枚交換を改善が止まるまで繰り返し、重いカードを軽いカードに替えた予備案も作ります。基本土地17枚を追加し、評価順にT4マナの足切りを確認します（先後各2,000回、seed 42、平均6.5以上）。不成立なら明示して終了します。両Botに同じ構築処理を適用します。
- 色補正変更前の1,000卓の比較で通過はalsa-colorが986件、最大化が988件。両方通過した974件で平均推定値57.404%と64.395%、平均ALSAは5.120と4.986。最大化側が965件で上回りました。最大化側の628件が白赤で、緑白は0件でした。探索と採点が同じ評価式なので、実戦での改善幅は未検証です。

通常実行はRustのみ。カード評価を更新したらTRKカードキャッシュを用意し、`python3 scripts/export_pick.py` のあと再ビルドします。係数も再生成する場合はNumPyを入れ、同じ17Lands PremierDraftCombinedのスナップショットを `--premier CSV.gz` で指定します。

## LLM で席0を試す

Rust に加えて Python 3.11 以上を使用します。追加の Python パッケージは不要です。リポジトリのルートで実行します。

```sh
# API不要。席0が先頭を選択し、他席は既定のBotで進行
python3 scripts/pick.py --mock --seed 42 --picks 42
# 初回および rarity 未対応の旧キャッシュから更新する際に、MTGJSON の TRK と SDS から341枚の情報を取得
python3 scripts/trk_cards.py
```

[MTGJSON](https://mtgjson.com/) の取得には curl が必要です。カード情報は data/cache に保存し、Git の管理対象外です。

各カードの `rarity` は `common`、`uncommon`、`rare`、`mythic` のいずれかです。現在の候補 `pack` と取得済みの `pool` の両方に含めます。同名の別印刷は小さい通常のコレクター番号を優先します。特定のパックでの出現率や印刷仕様を表す値ではありません。

Chat Completions 互換の接続先とモデル名を明示します。以下は macOS のターミナルでローカルサーバーを使う例です。URL とモデル名は環境に合わせて変更してください。

```sh
python3 scripts/pick.py --endpoint http://127.0.0.1:8000/v1/chat/completions --model YOUR_MODEL --seed 42 --picks 1
```

- 外部接続は HTTPS のみ。Bearer 認証が必要な場合だけ環境変数 DRAFT_API_KEY を設定してください。設定中はローカルを含む指定先に送信されるため、接続先変更時は解除してください。リダイレクトと自動再試行は行いません。
- 既定は1手。最大42手で各手1リクエストです。モデルの利用料に注意してください。任意の `--log runs/trial.jsonl` で候補ID、選択、根拠、次の方針を記録します。既存ログは上書きしません。
- 送信内容は判断指針、セット、手番、席0の候補と取得済みカードの情報、前回の方針です。モデルは例のようにJSONだけを返します。IDは cards.txt の0始まりの行番号です。
- 応答例は `{"card_id":41,"reason":"色マナを補う","plan":"青の軽量札を優先"}`。不正なJSON、候補外のID、空の説明、HTTPエラーでは停止します。
- 他7席の方針は `--bots alsa-color`（既定）、`--bots alsa`、`--bots first` で選べます。シードが同じでもモデルの回答によって後続の候補は変わります。

Rust CLI の `trk-agent <seed> [policy]` は、席0の候補ID配列を標準出力に1行ずつ出し、標準入力から選択IDを1行ずつ受け取ります。EOF で途中終了できます。HTTP 通信と方針の引き継ぎは Python 側が担当します。通信テストは `python3 scripts/test_pick.py` でローカルのみで実行できます。

## TRK のデッキ構築と比較

```sh
# seed 42 の席0（0〜7）の補正前後のデッキリストを表示
cargo run --release --locked -p draft-cli -- trk-deck 42 0
# 同じ取得プールで1,000卓を比較
cargo run --release --locked -p draft-cli -- trk-eval 42 1000
```

全席が alsa-color で42枚ずつ取得します。全10色ペアで非土地23枚をALSA昇順に選び、合計ALSAが最小の構成を比較基準にします。補正ありでは各ペアで控えとの1枚交換による最大の改善を繰り返し、改善が止まった時点のスコアが最も高いペアを採用します。局所探索なので大域最適は保証しません。

スコアは合計ALSAと以下のペナルティの和を負にした値です。重みは手動設定です。

- マナ域ごとの推奨範囲は1以下、2、3、4、5、6以上の順で0〜3、4〜7、4〜6、3〜5、1〜3、0〜2枚。各範囲からの逸脱枚数の二乗に0.35を掛けます。
- クリーチャー14〜17枚からの逸脱枚数の二乗に0.55、2マナ以下のクリーチャー4枚への不足枚数の二乗に0.90を掛けます。宇宙船は印刷タイプで数え、Xは0とします。
- 基本土地17枚を色シンボル比で配分します。両色が必要な場合は各7〜10枚。3マナ以下で同色2シンボル以上の呪文がある色は最低8枚とし、その呪文1枚につき9枚への土地不足1枚ごとに0.20を加算します。混成は片色のみ使える場合にその色の要求として数えます。特殊土地、タッチ、能力やシナジーは未評価です。

集計の分母は2色以内で非土地23枚が揃った席数（built）です。early は2マナ以下のクリーチャー、mv3 は3マナの非土地です。pool_early_le2_in_selected_pair は補正後の採用色で取得プール全体にも軽量クリーチャーが2枚以下の席数です。勝率推定は行いません。

同梱の data/trk/deck.tsv は [MTGJSON](https://mtgjson.com/) のキャッシュからカード名、分類、マナ総量、通常色シンボル、推定パワー、伝説・Xのフラグを辞書順で抽出しています。再生成には `python3 scripts/trk_cards.py` の後に `python3 scripts/trk_deck.py` を実行します。

## 40枚デッキの相対評価（試作）

```sh
# 初回およびRust側の更新時にビルド
cargo build --release --locked
# 初回のみ、カード情報を取得
python3 scripts/trk_cards.py
# 同一プールの構築前後をオフラインで比較
cargo run --quiet --release --locked -p draft-cli -- trk-deck 42 0 | python3 scripts/judge.py --trials 100000
# 任意の2デッキを比較（各行は枚数、空白、英語カード名。メイン40枚のみ）
python3 scripts/judge.py a.txt b.txt
```

### マナカーブの足切りと構築評価

1. `judge.py` と `ratings.py` は `trk-tempo` で先後各2万回、seed 42でT1〜T4の累計使用マナを測ります。先後の平均が暫定値6.5未満なら要再構築です。比較時は `curve_rejected` で終了し、勝者を決めません。値はローカルの `curve_gate` にだけ出します。対象がなくても支払える呪文を使い、初手補正、マリガン、能力は未考慮です。基本土地1〜2種類に対応。`--min-mana` で閾値を変更でき、特殊土地などで `--no-tempo` を指定すると未検査のまま構成を確認できます。
2. 各デッキを単独で分類し、13戦略から主戦略 `archetype`（該当なしはnull）と構築方針 `posture` を選びます。旧形式のプランは再分類してください。`fit` は各戦略の供給と報酬の充足率をそれぞれ100%で打ち切った調和平均です。片側が0なら0%。基準は `archetypes.LIMITS` の観測集団の定義を流用し、最適枚数としての検証はしていません。選んだ戦略の該当カードを `support_cards` に出します。
3. LLMが分類する段階ではカードの事前値を伏せます。分類後に `card_values` として各非土地の採用枚数、該当タイプの評価、参照した戦略を渡します。LLMは本文や実際の構成を踏まえ、合致率と個別価値を分けて説明します。役割ごとの必要枚数や合計点は使いません。

[TRKの個別事前値](data/trk/prior/type_values.tsv) は非土地300枚に速攻・中速・消耗戦の3値を付けた暫定評価です。0は通常採用困難、2は穴埋め、3は標準、4は優先、5は最上位。0.5刻みで、勝率からの換算ではありません。戦略別に47件の理由付き評価があります。同じカードと戦略に一致する行があれば該当列を採用し、比較用に基準値も示します。一致しなければ `all` 行の同じ列を使います。戦略別の値は成立前提なので、構成が不足する場合はLLMが再検討します。

[補正前後のデッキ勝率予測の比較](data/trk/review_benchmark.md) は補正に使わなかった2イベントの1,880デッキで検証しています。

[17Landsによる補正記録](data/trk/type_reviews.md) に色別31件、戦略別12件を記載しました。通常はデッキの基本土地が2種類ならその色ペアの評価を使います。単色や3色以上の基本土地では事前値を維持します。特殊土地やタッチは色の推定に使わないため注意してください。該当する戦略行があればその行だけを参照し、同色のallと重ねません。ピックでは初手から候補ごとに `color_reviews` を進路別に提示します。

`judge.py`、`ratings.py`、`pick.py` に `--prior-values` を付けるとこの補正だけを無効化します。別途指定した実績オプションは独立です。[補正値と理由](data/trk/type_reviews.tsv) を編集後、`python3 scripts/type_review.py` で統計条件を検証し、記録を再生成できます。

| Starfleet Spanner Jockey | 速攻 | 中速 | 消耗戦 |
|---|---:|---:|---:|
| 基準 | 2 | 3 | 4 |
| 非生物呪文 | 3.5 | 3.5 | 4 |
| 宇宙船の配備 | 3 | 4 | 4 |

単体の `ratings.py` は未分類なら `type_values` に全候補を出します。`pick.py` はカードキャッシュがあれば初手から `structure.pack_values` と `pool_values` を分けて渡し、現在の方針に対応する列で比較します。色ペアごとの合致率はカット前の暫定値です。ピックではシミュレーターを使いません。

```sh
python3 scripts/ratings.py < deck.txt
python3 scripts/ratings.py --request < deck.txt
python3 scripts/ratings.py --plan examples/trk42-plans.json --side B < deck-b.txt
python3 scripts/benchmark_fit.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz
```

17Lands TRKの下記1,390件で先後各2,000試行。足切り21件は52勝/115戦、5勝以上5件、7勝0件。通過1,369件は4,282勝/8,126戦。通過した青赤で非生物呪文の合致率100%は247勝/457戦、未満は98勝/169戦。操作者や他の戦略を調整していない記述統計です。各割合を勝率に換算しません。

外部判定を選ぶ場合は `--endpoint URL --model NAME` を指定します。通常は分類2回と比較2回、同一リストなら分類1回と比較2回です。指定先には分類時に1デッキ分、比較時に両デッキ分の情報を送信し、設定済みなら DRAFT_API_KEY を使います。`--plans` で分類を再利用する場合は比較2回のみです。

`verdict` は元の向きで A、B、tie（互角）、unknown（根拠不足）、inconsistent（順序で判定不一致）を返します。`profiles` に分類、合致率、カード別の事前値、`original.assessments` と `swapped.assessments` に指標ごとの評価が入ります。swapped のAとBは逆です。判定はモデルの選好で、勝率ではありません。

オフラインで代行する場合は、最初の出力の `classification_system` と `classification.A` または `classification.B` だけを使って個別に分類し、2回答をA・BをキーにしたJSONにまとめます。次に `--plans` の出力の `system` と `original`、`swapped` をそれぞれ使い、比較回答2件を順番通りの配列にします。次の例は同一会話内での代行結果を再生するもので、外部通信はありません。

```sh
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --trials 10000 --plans examples/trk42-plans.json
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --trials 10000 --plans examples/trk42-plans.json --reports examples/trk42-reports.json
```

テストは `python3 -m unittest discover -s scripts` で実行できます。

## 旧評価の検証記録（通常評価から除外）

### 4ターン目までの展開評価



- 初手7枚からその時点の手札だけを使い、土地を毎ターン最大1枚置きます。支払うマナ、追加するパワー、呪文数の順に大きくなる組み合わせを選び、同点なら土地の色の偏りを抑えます。
- mana_spent は累計使用マナの平均、multi_spell は1ターンに2呪文以上唱えるターンが少なくとも一度ある割合。power_t3 と power_t4 は各ターン終了時の推定総パワーの平均、positive_power_t2 は2ターン目に正のパワーを出せた割合、power8_t4 は4ターン目に8以上の割合です。
- 基本土地、混成、同名伝説の重複回避に対応。印刷パワーに scripts/trk_deck.py の7種の即時トークンを加算します。X呪文は除外し、可変パワーは0とします。マリガン、加速、追加ドロー、相手、戦闘、配備、強化、呪文の対象や追加コストは未処理です。値は支払いと展開の目安で、実際の攻撃力や勝率を示しません。

### 17Landsの勝敗との比較

[17Lands TRK PremierDraftCombined 対戦CSV](https://data.17landscapes.com/analysis_data/game_data/game_data_public.TRK.PremierDraftCombined.csv.gz) の2026-12-08版（CC BY 4.0）を圧縮状態で指定します。

```sh
cargo build --release --locked
python3 scripts/benchmark_tempo.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz
```

PremierDraftの完走記録から全試合同一デッキ、40枚、基本土地2種類計17枚、2色タッチなしを選びます。赤黒は開発用に分けます。出力は各指標名、7勝側の値が大きい組数（同値は0.5）、色ペア内で指標の低い順に5分割した各群の合算ゲーム勝率です。negative_alsa は非土地の平均ALSAの符号を反転。t2_body は先手8枚から生物を支払える確率の厳密値です。各指標は先手で比較します。

組比較では色・ランク・過去勝率区分が同じで区分値0.35以上の7勝と0〜2勝を出現順に重複なく組みます。五分位の集計ではこれらのランク・勝率条件を課しません。LLM判定や外部通信は行いません。

### 仮想戦闘による回避能力の比較

`trk-tempo` の出力は従来通りです。`trk-combat <seed> <trials>` は同じ40個のIDを標準入力から受け、先手と後手ごとに従来の6項目と戦闘18項目を scripts/tempo.py の順で返します。

4ターン目終了時の盤面を固定し、次の自ターンの追加呪文なしの総攻撃と、全員を防御に残した場合を別々に試します。各試行で同じ盤面を再利用し、前の戦闘による損失は引き継ぎません。

| 指標の末尾 | 仮想盤面 |
|---|---|
| small | 2/2 |
| standard | 2/2、3/3 |
| large | 4/4、3/3 |
| wide | 1/1を3体、2/2 |
| air | 飛行2/2、到達2/4 |
| stall | 3/3を2体、4/4、飛行2/2 |

- attack は通る打点、defend は防いだ打点の平均です。別途5/5トランプル、3/3威迫に対する防御も測ります。
- evasion_standard は同一盤面で飛行、威迫、トランプル、ブロック禁止などを取り除いた場合からの増分です。二段攻撃とパワー修整は両方に残します。unopposed はブロッカーなしでの打点です。
- 防御側は合法なブロックを列挙し、被ダメージ、自分の死亡数、生存した攻撃者数の順に最小化します。複数ブロックの割り振りは固定順です。attackers_surviving と blockers_killed は標準盤面での平均生存攻撃者数とブロッカー死亡数です。攻撃者の選別や交換のカード価値は未評価です。
- 飛行、到達、威迫、トランプル、接死、先制攻撃、二段攻撃、防衛などと、一部の全体修整、総パワー8条件、トークン生成を扱います。装備、宇宙船の配備、除去、戦闘トリック、過去の誘発や死亡履歴は未処理です。Starfleet Spanner Jockey は追加呪文がないため防御専用です。カード別の対応は combat.rs と scripts/trk_deck.py にあり、後者で data/trk/combat.tsv も再生成できます。
- 上記 benchmark_tempo.py で6盤面の単純平均と標準盤面の回避有無を比較できます。出力する予測は個々の指標を単独で比べたもので、LLM判定ではありません。勝敗は相手や引きにも左右されます。

### 序盤対応力

無作為の初手7枚から先手と後手別に、T2までに見た8枚または9枚とT3の追加1枚を組合せで数えます。基本土地1〜2種類に対応。色拘束と混成を考慮し、T2からT3に追加できる土地は1枚までです。

- `t2_interaction`、`t3_interaction` は各ターンに妨害のコストを払える確率です。対象は非アーティファクトの2マナ2/2。対象、攻撃、打ち消しの機会があると仮定します。対象の用意や実際の除去成功までは判定しません。
- `t2_response` はブロック可能な生物または対応する妨害のどちらかをT2に支払える確率です。両方あっても1回と数えます。Boarding Action などのトークン生成も含み、ブロックできない生物や事前に自軍生物を要求する格闘などは除きます。カード別の対象範囲は scripts/early.py で管理します。
- `t2_then_t3_response` はT2とT3の両方で異なる現物のカードを使える確率です。相手の脅威の数、戦闘結果、誘発・追加ドロー、墓地からの再使用は扱いません。
- `early_response` はT2対応率と連続対応率の先後平均を等分して、TRK標本の平均と標準偏差で標準化した第6軸です。展開力や干渉力と相関するため重複加点に注意してください。単体CLIでは `early_rates` に各確率を出力します。

### 実績分布とLLMの参考情報

`data/trk/distribution.tsv` は上記の17Lands実戦ログ（2026-12-08版）から抽出した1,390デッキを各1件として集計しています。全体・色ペア別の11集団、共通6軸と先後別35指標の計836行です。試合数で重み付けせず、勝敗も分類に使いません。n は欠損を除く件数、mean は平均、variance は分母nの母分散です。各軸は従来の標準化後の値、個別指標は元の単位を使います。

```sh
# Rustリリースビルド、カード情報キャッシュ、上記の対戦CSVを使用
python3 scripts/build_distribution.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz
```

各指標は平均との差を標準偏差で割り、絶対値0.5未満は平均付近、0.5以上は高め・低め、1.5以上はかなり高め・かなり低めと記述します。30件未満、分散ゼロ、測定不能は高低を判定しません。同色ペアは基本土地の種類から判定します。全体と同色は重なる集団です。相対的な高低は強弱や勝率を意味しません。

### TRKの固定配点による比較基準

```sh
cargo build --release --locked
# 上記の対戦CSVを使い全指標を再検証
python3 scripts/benchmark_ratings.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz
```

指標は17Landsの上記TRK標本1,390件を基準に、平均50、1標準偏差15点で0〜100に収めます。勝率ではありません。参照値は data/trk/reference.json に保存し、ベンチマークに `--write-reference` を付けると再生成できます。標準化に勝敗は使いません。基準分布と評価対象は同じ標本です。

| 軸 | 入力 | balanced | pressure | attrition |
|---|---|---:|---:|---:|
| development 展開 | 累計マナ、複数行動率、3Tパワーの各標準化点の平均 | 20% | 30% | 10% |
| attack 攻撃 | 仮想6盤面の平均貫通打点 | 15% | 30% | 5% |
| defense 防御 | 同じ6盤面で防いだ打点の平均 | 15% | 5% | 25% |
| resources リソース | 手札補充、継続効果、手札破壊の概算 | 25% | 10% | 35% |
| interaction 干渉 | 除去や打ち消し、バウンスやタップ等の半額換算 | 25% | 25% | 25% |
| early_response 序盤対応 | 従来の固定配点では不使用 | 0% | 0% | 0% |

比較用の `balanced_early` は balanced の展開力と干渉力を各5ポイント減らし、序盤対応力に10%を配分します。

- シミュレーションは先後各1万回の平均。回避能力の差分は攻撃に含まれるため再加点しません。単体評価とペア比較では共通カードの引き順の合わせ方が異なり、試行誤差が生じます。
- data/trk/roles.tsv はカードの役割を手動で見積もった表です。extra は補充・回収、engine は継続効果・再利用、discard は相手の手札損失、answer は除去等、delay は一時妨害。無条件の1ドロー付き生物や確定除去を各軸の1単位の目安とします。モードは一部ずつ評価し、表にない効果は加算しません。実際に引いた枚数・解決した回数ではありません。Andromedan Automatons の初回サーチと Rutherford のアーティファクト探索は枚数から別途概算します。
- balanced は構成点、pressure は攻撃重視、attrition は消耗戦重視です。各軸と配点は仮説で、両戦略の高い方を自動採用しません。overall は balanced 60% と非土地平均ALSAを反転・標準化した点40%の和です。
- 検証は色・ランク・過去勝率区分を揃えた7勝対0〜2勝の77組と、これらを除く5〜6勝対1〜3勝の112組です。同点は0.5。追加の112組も同一セットの探索的比較です。各色でスコアの低い順に5分割して合算した実戦勝率も表示します。

## TRK-v1 個別カード事前評価

[data/trk/card_value.tsv](data/trk/card_value.tsv) はTRKとSDSを合わせた収録リスト341種の初版です。カード本文をもとにChatGPTが個別に見積もりました。入力にALSA、レアリティ、勝率を使う計算はありません。作成者は過去のTRK検証結果を見ています。新セットへの転用時は評価表をセットごとに作成し、実績検証の前に固定します。

非土地300種は、通常のドラフトデッキで支払いができた場面を想定します。標準的な3/3や相手の生物1体との確実な交換を1枚相当、1/1トークンを約0.4枚相当とした主観的な換算です。条件不成立や小型しか狙えない場合を割り引き、選択式は各モードの使用を想定して配分します。

| 列 | 意味 |
|---|---|
| board | 本体、トークン、装備品、強化、マナ基盤など解決直後の盤面価値。配備前の宇宙船の打点は含めない |
| hand | そのカード自身の消費を引く前の手札増減。追加コスト、相手への補償を差し引く。衝動ドロー等は使用可能性を割り引く |
| exchange | 除去、手札破壊、戦闘による交換。バウンスやタップによる一時的な妨害は部分評価 |
| later | 継続誘発、配備、墓地再利用などの追加価値。生存・誘発・追加コストを概算し、将来の負担は負値も許容 |
| context | 評価を左右する主な条件や能力を示すタグ。完全なルール記述ではない |
| grade | 0〜5の0.5刻み。コスト、色拘束、速さ、条件、柔軟性を含む独立した採用評価。0は原則不採用、2は穴埋め、3は標準戦力、4は優先採用、5は最上位。土地41種はマナ基盤として別評価 |

gross = board + hand + exchange + later、net = gross − 1。netには盤面やテンポが含まれるため、実際の手札差とは異なります。例えば Make It So のドロー2枚と1/1で2.4、消費後は+1.4。Fugitive Listener は3/1を0.6、相手の手札破壊を0.8として計1.4。Suurok-Class Science Vessel はドロー1、配備後の貢献0.8として計1.8。各値は仮説で、発動や生存を対戦ログから推定していません。

40枚入力では非土地の採用枚数加重平均を返します。Rutherford と Spock, Always Your Friend の hand は残り39枚中に対象がK枚あるとき上から6枚または4枚に1枚以上ある確率に置換します。Andromedan Automatons は同名n枚の初回サーチの総量を (n−1)×30/39 と仮定して各コピーに均等配分します。他のタグや grade は固定です。既存の14指標、LLM入力、ピックBotは変更していません。

```sh
python3 scripts/card_value.py "Fugitive Listener"
python3 scripts/card_value.py < deck.txt
target/release/draft-cli trk-deck 42 0 | python3 scripts/card_value.py
python3 scripts/benchmark_card_value.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz
```

2026-12-08版の1,390デッキでデッキ勝率とのPearson相関は gross −0.003、grade +0.092。色・ランク・過去勝率区分の各集団内で平均との差を取った1,088件では +0.018、+0.056。上記189組で高勝数側が上回った組数は101.5、105（同値0.5）。gross と非土地平均マナ総量の相関は +0.644。重いカードへの偏りがあるため、総合点への直接加算は避けます。既存標本での探索的な比較です。

### 個別カードの参考指標を選択する

`pick.py` と `judge.py` は、指定がなければカードの参考指標を追加しません。両方に同じオプションを使えます。

| オプション例 | 参照する情報 |
|---|---|
| `--card-metrics grade,gross` | TRK-v1の事前採用評価と総価値のみ |
| `--card-metrics board,hand,exchange,later` | 事前評価の内訳のみ |
| `--card-metrics gih,iwd --min-samples 300` | 各指標300件以上の実績のみ |
| `--card-metrics grade,gih,oh,gd,alsa,ata` | 選択した事前評価と実績を併用 |

ピックではパックと取得済みプール、比較では戦略分類が済んだ後の両デッキに限り、非土地の `card_reference` を追加します。デッキの14指標とは別に選べます。モデルには非土地カード種ごとの平均・母分散から求めた5段階の相対値を渡します。基準が30種未満なら判定を保留します。選択時の事前値は単体版で、40枚デッキ用の探索補正は適用しません。既存のRust Botや固定配点には影響しません。未知セットを想定した検証では実績項目を外してください。既存のBotやTRKの基準分布自体は実績由来です。

```sh
# 事前値のみで入力の組み立てを確認。mockは先頭を取得する
python3 scripts/pick.py --mock --picks 42 --card-metrics grade,gross --log runs/prior.jsonl
# 保存した戦略を使い比較入力を作成
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --plans examples/trk42-plans.json --card-metrics grade,gih,iwd
# カード別の数値と件数を確認
python3 scripts/card_metrics.py --card-metrics grade,gih,iwd "Kobayashi Maru Scenario" "The Naked Time"
# 非土地1種1票のPearson相関。--group-by は all / rarity / color / mana
python3 scripts/card_metrics.py --card-metrics grade,gih,alsa
python3 scripts/card_metrics.py --card-metrics grade,gih --group-by rarity
# 上記の17Lands公開CSVから集計表を再生成
python3 scripts/build_card_stats.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz --drafts data/raw/trk.csv.gz
```

[data/trk/card_stats.tsv](data/trk/card_stats.tsv) は上記17Landsの2026-12-08版（CC BY 4.0）からPremierDraftのみを再集計したものです。完走や土地枚数の制約は設けません。OHは初手、GDは途中ドロー、GIHは両者合計で、同じ試合の複数枚も数えます。サーチ列は加えません。GNDは各試合でデッキ枚数からOHとGDを引いた残り（最低0）。IWDはGIH勝率とGND勝率の差です。再ドローや集計期間などによりサイト表示と一致しない場合があります。ATAは1始まりの平均取得順、ALSAは既存のalsa.tsvを使います。どちらも小さいほど早い手順です。

生の勝率と差は割合（0.01が1ポイント）です。最低件数は既定100、IWDはGIH・GNDの少ない方を使用します。不足は個別表示でnull、相関ではペアごとに除外します。事前値には件数制限がありません。色・レアリティ別集計はカード本文キャッシュを使用します。既知セットの相関は未知セットでの精度を保証しません。

### セット事前分析 TRK-prior-v1

[分析結果](data/trk/prior/summary.md) に全色の戦略候補、10色ペアの内訳、コバヤシマルの相方を掲載しています。ルールと注意点はTRK向けに人手で確認した仮説です。英語のカード本文から候補を抽出し、実行時の外部LLMや勝率・取得順データは不要です。TRKは設計時に実績を確認済みの開発セットです。

```sh
# data/cache/trk_cards.json がなければ python3 scripts/trk_cards.py で準備
python3 scripts/set_analysis.py
# 実測パックを使う別集計も生成
python3 scripts/set_analysis.py --observed-packs
# 取得中のプール・完成デッキの戦略候補を個別に確認
python3 scripts/set_analysis.py --pool pool.txt
python3 scripts/set_analysis.py --pool deck.txt --deck
# 取得済みプールとパック、または各デッキに事前分析を付加
python3 scripts/pick.py --set-prior --bots first --mock --picks 42 --log runs/set-prior.jsonl
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --set-prior
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --set-prior --plans examples/trk42-plans.json
```

- 出力先は既定で `runs/trk-prior/`。 `--output` で変更できます。 `prior.json` に入力ハッシュ、カード別タグ、色・レアリティ・マナ域、戦略別の供給側と報酬側のカード一覧、特殊コンボの条件を収録し、 `summary.md` に概要を出力します。マナ域6は6以上、Xは0。生物サイズは数値で印刷された生物のみです。無色と混成を許容する2色候補には起動コストやタッチを含めません。
- `--observed-packs` のみ `packs.bin` を読み、別ファイル `observed_supply.json` に24パックの期待枚数、各カードの出現確率、指定2色での役割別期待枚数を出力します。1パック内の共起を維持して24回独立抽出した場合の確率です。自席の取得率、競合、コンボ成功率は未推定です。事前分析だけを再実行した場合、既存の実測ファイルは更新されません。
- `--pool` は「枚数 英語名」を1行ずつ指定します。 `--deck` を付けると40枚を要求し、非基本土地を含めて土地名を列挙します。特定の能力の成立確率は求めません。
- `--set-prior` は集計時と同じタグ抽出を初回に実行し、ピック時は取得済みとパック内の候補を分け、比較時は分類前から自分のデッキだけの情報を付与します。コピー枚数を合計し、土地名や種族の重複は除きます。異なる役割同士は重複し得ます。実績のカード指標は別の `--card-metrics` で選択します。既存の評価分布や対戦相手Botの設定は変更しません。
- `scripts/trk_mechanics.py` のタグは本文パターンによる候補抽出です。戦略名、想定色、コバヤシマルの敗北条件と回避方法の分類は事前定義です。強さや実現性を自動採点せず、対象の合法性、タイミング、競合をカード本文から確認します。既存のRust構築と戦闘シミュレーションには基本土地の制約が残ります。

### コンボとシナジーのLLM補正

[評価表](data/trk/prior/conditional.tsv) と [比較結果](data/trk/prior/validation.md) を参照してください。TRK-v1 の grade とカード換算値は維持します。V2は過去のTRK実績を見た上で作成した開発用仮説です。推論時は勝率、取得順、封入率を読み込みません。

```sh
# 個別カードの一次評価と二次評価
python3 scripts/conditional.py "Kobayashi Maru Scenario"
# 40枚からLLM用の確認項目と本文を出力。非基本土地に対応
python3 scripts/conditional.py --deck deck.txt
# 既存の比較機能で固定値を確認
python3 scripts/card_metrics.py --card-metrics grade,base,gih
# パックの各候補を取得済みプールだけで評価
python3 scripts/pick.py --conditional --set-prior --mock --picks 42 --log runs/conditional.jsonl
# 分類後に両デッキの条件別評価を独立して付与
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --conditional --set-prior --plans examples/trk42-plans.json
# 旧方式の再現専用。--games を付けると旧閾値の検証も実行
python3 scripts/benchmark_conditional.py --games data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz
```

- `--conditional` を付けると、カード本文と構成をもとにLLMが補正を決めます。134種には確認項目を渡します。他のカードの組み合わせも評価できます。必要な相方、順序、色、リスク、リソースの競合を確認します。コンボの成立率や誘発回数をシミュレートせず、採用枚数による自動加減点も行いません。
- ピックでは選んだカードの補正を `adjustments` 配列で返します。デッキ比較では戦略分類を終えた後、順序ごとに `adjustments.A` と `adjustments.B` の各配列に記録します。要素は `{"card":"Kobayashi Maru Scenario","direction":"up","reason":"譲渡役を確保済み。敗北誘発前に渡す必要がある"}` の形式です。direction は up、down、hold のいずれか。補正なしは空配列です。以前の比較回答を再生する場合はフラグを外すか、補正を含む回答を用意してください。
- `--mock` は先頭のカードを選び、補正を生成しません。 `--set-prior` は構成情報、 `--card-metrics base` などは静的な事前値を追加する独立のオプションです。Rustの通常の展開・戦闘シミュレーションは維持します。
- [TRK-v2の検証記録](data/trk/prior/validation.md) は過去の枚数閾値方式の結果です。旧補正処理は比較再現用の `legacy_conditions.py` に隔離しました。LLM補正の精度は未検証です。

### 色ペア・戦略別の実績をカード評価に反映する

[色ペアと戦略別の実績](data/trk/archetypes.md) ／ [役割別レビュー12件](data/trk/role_feedback.json)

実績を使う明示的なオプションです。データは上記の17Lands TRK PremierDraftCombined 2026-12-08版（CC BY 4.0）を加工しました。TRKの事前評価、固定配点、Rust Botは書き換えません。

1. セット分析の13戦略について、カード本文のタグから供給側（source）と報酬側（payoff）を抽出します。1枚が両方を兼ねることがあります。
2. PremierDraft のタッチなし、主色2色、40枚の96,073試合を、試合ごとのメインデッキで分類します。完走は要求しません。10色ペアに各13戦略を照合し、該当する戦略をすべて記録します。分類の目安は scripts/archetypes.py の LIMITS です。原則コピー枚数を使い、worlds の供給は土地名、federation は非ボーグの種族の重複を除きます。これらの閾値は集計対象を決めるための仮説です。
3. 色全体と戦略内の合算勝率、該当する非土地のGIHとIWDを集計します。個別カードの確認時には同じ色で戦略に該当しない試合とも比較します。戦略内の各カード自身も分類に含まれるので、採用による因果効果は推定できません。ランク・技量差、戦略の重複にも注意してください。
4. カード別の出力をLLMが読み、セット、色、戦略に合わせた補正案をJSON配列で返します。方向は up / down / hold です。レビューを保存し、下記の検証で役割・重複・観測数・理由をチェックします。TRKの例はこの会話で個別に評価したものです。
5. 保存した案を次のピックやデッキ比較の参考にします。現在の構成を見てLLMが最終的な補正を決めます。個別カードの事前値に数値を機械的に加算する処理はありません。

```sh
# 集計済みデータから青赤の非生物呪文戦略を調べる。--card は複数指定可
python3 scripts/archetypes.py --color UR --plan spells --card "Academy Instructor"
python3 scripts/archetypes.py --validate data/trk/role_feedback.json

# 色・戦略別の実績だけを追加してピック入力を確認
python3 scripts/pick.py --mock --picks 42 --archetypes --log runs/roles.jsonl

# 既存レビューも参照する。戦略分類後の比較入力を作る
target/release/draft-cli trk-deck 42 0 | python3 scripts/judge.py --plans examples/trk42-plans.json --role-feedback data/trk/role_feedback.json

# 固定スナップショットから再生成する場合のみ。セット分析タグや分類条件を変更したら再集計する
python3 scripts/archetypes.py --build data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz --summary > data/trk/archetypes.md
```

- `--archetypes` は `--conditional` の回答形式も有効にします。`--role-feedback FILE` はさらに事前レビューを渡します。無指定なら色・戦略別の実績表を読みません。モックは入力とログだけを検証します。
- ピックは全色ペアの実績とパックの役割を提示し、取得済みの非土地を最も多く使える色ペア（同率含む）を詳しく扱います。色未定時のレビューや、cohort=false の戦略は候補です。パックの別候補は取得済みに含めません。完成デッキは基本土地2種類から推定した色で条件を満たす戦略のみ扱います。提示する詳細は色ごとに最大3戦略で、レビューの有無、構成との一致、役割枚数順です。
- `--min-samples` は既定100です。勝率には試合数、GIHには引いた延べ枚数、IWDには引いた枚数と引かなかった枚数の両方を要求します。不足時は値を伏せます。実行時に閾値を上げた場合、根拠不足となった up / down は適用候補から外します。
- `data/trk/archetypes.tsv` の card_id は cards.txt の0始まりの行番号です。−1は集団のドラフト数・試合数・勝数、その他はカードの観測数・勝数です。allは色全体です。集団の行とカードの行で未使用の列は0です。

### TRKの乗算方式を比較する

`trk-max`、`trk-max-pick`、`trk-max-eval` の直後に `--common`（共通倍率）または `--shrink`（色・主戦略別の縮小推定）を指定できます。省略時は従来のロジスティック回帰です。[1,000卓の比較と注意点](data/trk/review_benchmark.md) を参照してください。係数表は `scripts/export_pick.py --premier` の実行時に既定方式と一緒に再生成されます。

```sh
cargo build --release --locked
target/release/draft-cli trk-max-eval 0 1000 8
target/release/draft-cli trk-max-eval --common 0 1000 8
target/release/draft-cli trk-max-eval --shrink 0 1000 8
```

### 実際のピックとの比較

[ContenderDraft 1,202件の比較と7勝例](data/trk/pick_replay.md)。17Lands の同一スナップショットから PremierDraft で集計した Bot を ContenderDraft で比較。抽選期待は本人が選んだカードの選択確率を各手で平均した値です。最頻は毎手で最大確率のカードを選びます。本人の履歴に戻すため、Botが独自にドラフトした場合の勝率は測れません。

```sh
# data/raw/trk.csv.gz と data/cache/trk_cards.json は import_trk.py と trk_cards.py で準備
cargo build --release --locked
python3 scripts/benchmark_picks.py data/raw/trk.csv.gz
```

単発比較は `trk-compare-pick <seed> [samples]` に `trk-max-pick` と同じ入力を渡します。各行のJSONは提示順の抽選重み（alsa、color）、従来方式と縮小方式の推奨ID（original、shrink）、縮小方式の候補別予測値（values）を返します。

### カード別・枚数別の残差補正

`trk-max`、`trk-max-pick`、`trk-max-eval` に `--residual` を指定できます。既定と `--shrink` は従来通りです。[予測精度、ピックの偏り、係数の読み方](data/trk/residual_benchmark.md) を参照してください。係数は同梱しているため、通常の実行に再推定は不要です。

```sh
cargo run --release --locked -p draft-cli -- trk-max-eval --residual 0 1000 8
# 係数の更新時のみ。Python 3.11+ と NumPy、TRKカードキャッシュを使用
python3 scripts/fit_residual.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz data/raw/game_data_public.TRK.TradDraft.csv.gz
```

### 色ペア別の確率校正

`trk-max`、`trk-max-pick`、`trk-max-eval` で `--calibrated`（全適用）または `--calibrated-half`（校正前後の平均）を選べます。両方とも `--residual` のカード係数を使用します。オプションは一つだけ指定します。既定の動作は維持しています。[勝率帯ごとの検証と1,000卓の結果](data/trk/calibration_benchmark.md)

```sh
cargo build --release --locked
target/release/draft-cli trk-max-eval --calibrated-half 0 1000 8
target/release/draft-cli trk-max-eval --calibrated 0 1000 8
# 残差モデル更新後のテーブル再生成。--nested を外すと追加の交差検証を省略
python3 scripts/calibrate_pick.py data/raw/game_data_public.TRK.PremierDraftCombined.csv.gz data/raw/game_data_public.TRK.TradDraft.csv.gz --nested
```

テーブルはビルドに埋め込まれます。再生成後にビルドしてください。

### 100%校正時の取りこぼし検証

`trk-audit` は取得した42枚からの厳密な構築と現行構築を比較します。`--swaps` は他席も再生するピック変更と色固定方針を追加します。[検証結果・出力の読み方](data/trk/pick_audit.md)

```sh
cargo run --release --locked -p draft-cli -- trk-audit 0 1000 8
cargo run --release --locked -p draft-cli -- trk-audit --swaps 495 1 8
```

### 受け入れを考慮するピック

`--open` は100%校正を使い、第1パックで次の一手の有効候補数を加味します。既定の挙動は維持します。[判定方法と比較結果](data/trk/open_benchmark.md)

```sh
cargo build --release --locked -p draft-cli
target/release/draft-cli trk-max --open 1011 8
echo '| 258 244 227 196 245 72 108 270 200 272 47 191 109 168' | target/release/draft-cli trk-max-pick --open 1011 8
target/release/draft-cli trk-open-eval 1000 1000 8 > open.csv
```

### 3手先までのピック比較

`--lookahead` は100%校正を使い、初手から5手目まで上位4種を16通りの仮想卓で比較します。各卓で次の3枚を順に選び、3手後の平均予測が最大のカードを取ります。[条件・検証結果](data/trk/lookahead_benchmark.md)

```sh
cargo build --release --locked -p draft-cli
target/release/draft-cli trk-max --lookahead 2003 8
echo '| 291 322 304 79 263 337 285 221 118 41 130 7 207 146' | target/release/draft-cli trk-max-pick --lookahead 2003 8
target/release/draft-cli trk-open-eval --lookahead 2000 1000 8 > lookahead.csv
```

### 色を固定するタイミングの検証

`trk-audit --timing` は現行Botの完成色を事後に与える条件と、その時点で予測する条件を比較します。[実験条件と結果](data/trk/color_timing.md)

```sh
cargo run --release --locked -p draft-cli -- trk-audit --timing 0 1000 8 > timing.csv
```
