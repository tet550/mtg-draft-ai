# 対戦プログラム（battle-sim）

MTG Arena の Star Trek（TRK）のリミテッドのデッキを、AI どうしで対戦させて、勝率を出すプログラムです。[mtg-draft-ai](https://github.com/tet550/mtg-draft-ai) のデッキ評価関数（デッキのリストから勝率を推定する式）が見落としている、カードの組み合わせの良し悪しを補うために作ります。

**いまは仕様を書いた段階で、プログラムはまだありません。** 作る順番と、次へ進む条件は[仕様](docs/spec.md#作る順番)にあります。

専用のリポジトリを作るまで、mtg-draft-ai の `battle-sim/` に置いています。必要なものはこの中にそろえ、そのまま移せるようにしています。

## 文書

| 文書 | 中身 |
|---|---|
| [仕様](docs/spec.md) | 目的、使い方、試合の組み方、速さの目標、確かめ方、作る順番 |
| [ルール](docs/rules.md) | 1試合の進め方と、実際のルールとの違い |
| [カードの効果の書き方](docs/cards.md) | 効果を書く語の一覧と、341枚の対応状況 |
| [AI](docs/ai.md) | 手の選び方 |
| [data/effects.txt](data/effects.txt) | 341枚の効果の定義 |

## データの出典

- カードの情報は [Scryfall](https://scryfall.com/) から取得しています。カードのテキストと画像の権利は Wizards of the Coast などの権利者にあります。Scryfall および Wizards of the Coast の公認ではありません。
- 使用枚数と相手のデッキ: Data from [17Lands.com](https://www.17lands.com/public_datasets), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). 抽出・加工しています。
