# mtg-draft-ai

MTG Arena の Star Trek (TRK) ドラフトを、17Lands の公開データを使って研究するプロジェクト。0から再構築中で、以前の Rust の実装は [コミット b43de92](https://github.com/tet550/mtg-draft-ai/tree/b43de9207469cc6872feb6a92ce3d4918709217e) にあります。

自分でドラフトして採点できるサイト「ドラフト模試」: https://tet550.github.io/mtg-draft-ai/

## 成果物

| 成果物 | できること | 使い方 | 検証の記録 |
|---|---|---|---|
| デッキ評価関数 | デッキのリストから、勝率を推定する | [deck_winrate.md](docs/deck_winrate.md) | [検証](archive/deck_winrate_validation.md) |
| ドラフト環境 | 17Lands の実際のドラフトで取り方を試し、組めるデッキの推定勝率で比べる | [draft.md](docs/draft.md) | [検証](archive/best_deck_validation.md) |
| 最高デッキ | 卓ごとの、取れたカードで組める推定勝率の最も高いデッキ（ピックの上限の目安）を探す | [best_deck.md](docs/best_deck.md) | [検証](archive/best_deck_validation.md) |
| ピック（先読み） | 取ったカードと今のパックから、候補を順位付けする | [pick.md](docs/pick.md) | [方式の比較](archive/pick_methods.md)、[検証](archive/pick_validation.md) |
| ドラフトのサイト | ブラウザで自分でドラフトし、デッキを組んで採点する | [web.md](docs/web.md) | - |

## デッキ評価関数

完成したデッキのリストから、そのデッキの勝率を推定します。

```sh
# Python 3.11以降。追加パッケージ不要
python3 scripts/deck_winrate.py デッキ.txt
```

デッキリストの形式、出力の読み方、Python からの呼び出し、当たり具合、使うときの注意は [デッキ評価関数の使い方](docs/deck_winrate.md) にまとめています。

## ドラフト環境と最高デッキ

17Lands の実際のドラフトを卓にして、席0に好きな取り方をさせ、取ったカードで組めるデッキの推定勝率で取り方を比べます。同じ卓で、17Lands の利用者のピックと、取れたカードから組める推定勝率が最も高いデッキ（最高デッキ。ピックの精度の上限の目安）とも比べられます。

```sh
# 卓3の最高デッキと、そのためのピック
python3 scripts/best_deck.py --table 3
# Rust 版（rustup の stable。外部クレート不要）。同じ結果を約40倍の速さで出す
cargo run --release --locked -p best-deck -- --table 3
```

卓と取れるカード、取り方の試し方と比べ方は [ドラフト環境の使い方](docs/draft.md)、最高デッキの条件、探し方、精度、Rust 版は [最高デッキの使い方](docs/best_deck.md) にまとめています。

## ピック

取ったカードと今のパックから、どのカードを取るとよいかを順位付けします。候補ごとに残りのドラフトを何通りも試し、仕上がるデッキの推定勝率の平均で比べます。

```sh
# 取ったカードと今のパックを書いたファイルから、候補を順位付けする（Rust 版のみ）
cargo run --release --locked -p best-deck --bin pick -- list.txt
# ドラフト環境の卓3で、42手をピックする
cargo run --release --locked -p best-deck --bin pick -- --table 3
```

ファイルの形式、見込みの読み方、仕組み、精度は [ピックの使い方](docs/pick.md) にまとめています。

## ドラフトのサイト

ブラウザで、17Lands の実際のパックから42枚を取り、デッキを組んで、推定勝率で採点します。カードには、先読みの見込み（画面では「AI予想」）と17Lands の勝率（どちらも平均との差）、ピック率に加えて、利用者が取ったカードと、最高デッキ（画面では「理論最善デッキ」）がその手番で取るカードの印を重ねて表示します。採点では、同じパックの17Lands の利用者、先読み、最高デッキと比べ、1手ごとのピックも振り返れます。計算はすべてブラウザの中で行い、カードの画像は Scryfall から読み込みます。画面とカードは、日本語と英語を切り替えられます。

```sh
# 初回だけ: WebAssembly を作れるようにする
rustup target add wasm32-unknown-unknown
# target/web に組み立てて、http://localhost:8000 で開く
python3 scripts/build_web.py
python3 -m http.server -d target/web
```

main が変わるたびに、[GitHub Pages に公開](docs/web.md#github-pages-で公開する)します。画面の使い方、仕組み、コマンドとの違いは [ドラフトのサイトの使い方](docs/web.md) にまとめています。

## データ取得

```sh
# Python 3.11以降。追加パッケージ不要。元CSV（約84MB）は data/raw に保存し Git 管理外
python3 scripts/fetch_trk.py
# 日英のカードテキストなどを Scryfall から取得（cards.txt が必要）
python3 scripts/fetch_cards.py
# 手番ごとの取得率（元CSVが必要）
python3 scripts/pick_rates.py
python3 -m unittest discover -s scripts
```

元CSVは SHA256 を照合し、配布元が更新されていれば停止します。同梱データは2026-12-08更新版から生成しました。

対象は1手1枚取りの8人ドラフト、PremierDraft・ContenderDraft（BO1）と TradDraft（BO3）です。PickTwoDraft とシールドは含みません。

## 同梱データ（data/trk）

| ファイル | 行数 | 列 |
|---|---:|---|
| `cards.txt` | 341 | カード名。先頭行をID 0とする |
| `cards.json` | 341 | カードのルール情報と、英語版の画像の場所。ID順の配列 |
| `cards_ja.json` | 341 | 日本語のカード名・タイプ・テキストと、画像の場所。ID順の配列 |
| `packs.csv.gz` | 41,021 | draft_id, event_type, picks, packs |
| `drafts.csv.gz` | 41,053 | draft_id, event_type, wins, losses, player_games, player_win_rate, picks |
| `decks.csv.gz` | 54,397 | draft_id, build_index, main_colors, splash_colors, cards |
| `games.csv.gz` | 221,574 | draft_id, build_index, match_number, game_number, on_play, won, hand, drawn |
| `deck_model.json` | - | デッキ評価関数の点数。`scripts/fit_deck_winrate.py` で推定 |
| `pick_rates.csv` | 341 | id, name, seen, taken, rate, p1〜p14 |

- `cards` と `picks` は空白区切りのカードID。同じカードは枚数分繰り返します。
- **cards.json**: Scryfall の英語版。`id` と `name` は `cards.txt` と同じで、ほかは [Scryfall の項目名](https://scryfall.com/docs/api/cards)のまま（マナコスト、タイプ、テキスト、色、キーワード、レアリティ、P/T、出せるマナなど）。TRK 311枚と、パックに入るボーナスシート SDS 30枚。複数の版があるカードは番号が最小の版です。`image` は、Scryfall にある英語版の画像（672×936の WebP）の場所です。
- **cards_ja.json**: `id`、`name`、`type_line`、`oracle_text`、`image` のみ。コストなどは同じ `id` の `cards.json` を参照します。
  - 名前とテキストは Scryfall の日本語版。未収録の「All Good Things . . .」は [Gatherer](https://gatherer.wizards.com/TRK/ja-jp/226/all-good-things) の日本語版です。英語版と食い違う Drivnod のコストと自身の名前、Those Old Scientists の章番号は補正しました。
  - タイプ行は Scryfall にないため、`scripts/types_ja.py` の対訳から組み立てています。
  - `image` は Scryfall にある日本語版の画像（672×936の WebP）の場所。「All Good Things . . .」は英語版の画像です。
  - 基本土地5枚は `oracle_text` が空です。注釈文は英語版にあっても省略されていることがあります。
- **packs**: 17Lands の利用者が各手番に見たパックとピック。42手そろっていて、8手後に戻ってきたパックが初めのパックからピックを除いたものに含まれるドラフトのみです。`picks` は手番順の42枚、`packs` は手番順の42個のパック（`|` 区切り、各パックはカードIDの昇順）。行は draft_id の順で、行の位置が[ドラフト環境](docs/draft.md)の卓の番号です。
- **drafts**: `picks` は取得順のプール。`wins`・`losses` はイベント戦績。`player_games`・`player_win_rate` は17Landsが付けたプレイヤーの試合数と勝率の区分。
- **decks**: 使用したメインデッキ（基本土地を含む）。同じドラフトで組み替えると `build_index` が変わります。サイドボードは `picks` とデッキの差分です。色は17Landsの判定で、main が主な色、splash がタッチ色（WUBRG順、空はタッチなし）。
- **games**: 1行1試合。`on_play` は1が先攻、0が後攻。`won` は1が勝ち。`hand` は初手、`drawn` は通常のドローで見たメインデッキのカードID。`draft_id` と `build_index` で decks に対応します。
- **pick_rates**: パックにあったカードを、プレイヤーが取った割合。元CSVの全ピック（1,724,194回）から数えました。`seen` はパックにあった回数（同じカードが複数枚あっても1回）、`taken` は取った回数、`rate` は全体の割合、`p1`〜`p14` はラウンド内の手番ごとの割合です。パックにあった回数が30回未満の手番は空欄です。

### 元データの注意点

- 勝率は games から計算してください。イベント戦績は途中経過のまま、または試合記録の一部が欠けているドラフトがあり、BO1 の37,637件中、両者が一致するのは18,648件です。
- 試合記録のないドラフトが596件、最終手の記録がなく41手のドラフトが32件あります。
- 40枚でないデッキが4,774件あります（最大60枚）。除外していません。
- デッキ+サイドボードがピック履歴と一致しないデッキ（基本土地を除く）が47件あります。
- 色の値が試合によって異なるデッキが3件あり、最も多い値を採用しました。

## 調査の記録

これまでの調査結果と集計スクリプトは [archive](archive/README.md) にあります。

Data from [17Lands.com](https://www.17lands.com/public_datasets), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 抽出・加工しています。

カード情報と画像は [Scryfall](https://scryfall.com/) から取得しています。カードのテキストと画像の権利は Wizards of the Coast などの権利者にあります。Scryfall および Wizards of the Coast の公認ではありません。
