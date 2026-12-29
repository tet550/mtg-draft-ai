# ドラフト環境の使い方

17Lands の実際のドラフトを卓にして、席0に好きな取り方をさせ、取ったカードで組めるデッキの推定勝率で取り方を比べる環境です。同じ卓で、17Lands の利用者が実際に取ったカードと、取れたカードから組める最も推定勝率の高いデッキ（[最高デッキ](best_deck.md)。ピックの上限の目安）とも比べられます。推定勝率は[デッキ評価関数](deck_winrate.md)で計算します。

## 使い方

Python 3.11以降で動きます。追加パッケージは不要です。リポジトリの最上位で実行します。

```python
import sys

sys.path.insert(0, "scripts")
import best_deck as b

table = b.load_table(3)  # 卓3


def choose(step, pack):
    """取り方の例: 黒か赤で唱えられる土地以外のカードのうち、点数（deck_model.json の色によらない点数）が最も高いカード。"""
    ok = [i for i, c in enumerate(pack)
          if not b.TRAITS[c]["land"] and all(set(k) & set("BR") for k in b.TRAITS[c]["needs"])]
    return max(ok or range(len(pack)), key=lambda i: b.MODEL["cards"].get(b.CARDS[pack[i]]["name"], 0))


picks = b.draft(table, choose)  # 席0が取ったカードID（手番順）
ids, win = b.pool_deck(picks)  # 取ったカードで組めるデッキ（基本土地を含む40枚のカードID）と推定勝率
_, human = b.pool_deck(table.picks)  # 17Lands の利用者が取ったカードで組めるデッキ
mode, best, _, _ = b.solve(table)  # 卓3の最高デッキ。best.win が推定勝率
print(f"推定勝率 {win:.1f}%（17Lands の利用者 {human:.1f}%、最高デッキ {best.win:.1f}%）")
# 推定勝率 70.0%（17Lands の利用者 67.5%、最高デッキ 71.4%）
```

| 名前 | 中身 |
|---|---|
| `load_table(番号)` | 卓。番号は `data/trk/packs.csv.gz` の行の位置（0〜55,513）。ない番号は `ValueError` |
| `load_tables(始め, 数)` | 始めの番号から、数だけの卓を順に返す。数を省くと最後まで |
| `卓.picks` | 17Lands の利用者が取ったカードID。手番順の42個 |
| `卓.packs` | 17Lands の利用者が各手番に見たパック（カードIDの昇順）。手番順の42個 |
| `draft(卓, 取り方)` | 席0が取ったカードID。手番順の42個で、取れるカードがない手番は `None` |
| `pool_deck(取ったカード)` | 取ったカードで組める最も推定勝率の高いデッキ（基本土地を含む40枚のカードID）と推定勝率。`None` は除く。組めなければ `ValueError` |
| `solve(卓)` | 卓の最高デッキ。4つの値の2つ目の `win` が推定勝率 |

- 取り方は、手番とパック（カードIDのリスト）を受け取り、取るカードの位置を返す関数です。手番は0〜41で、ラウンド × 14 + ラウンド内の手番（どちらも0から）です。
- カードIDは `data/trk/cards.txt` の行番号（先頭行が0）です。`b.NAMES[ID]` が（英語名, 日本語名）、`b.CARDS[ID]` が `cards.json` の項目、`b.TRAITS[ID]` が土地か（`land`）や必要な色マナ（`needs`）などです。点数は `b.MODEL["cards"][英語名]` です。
- `pool_deck` は、最高デッキと同じ条件（[デッキの条件](best_deck.md#デッキの条件)）と探し方で組みます。1回約1秒です。`solve` は1卓に平均9秒ほどかかります。

### 多くの卓で比べる

最高デッキは、Rust 版で先に CSV に出しておくと速く比べられます（列は[最高デッキの出力](best_deck.md#出力)）。次の例は、卓0〜199で、最高デッキの主な色で唱えられる土地以外のカードのうち点数が最も高いカードを取る取り方を、最高デッキと比べます（1プロセスで約2分）。

```python
import csv
import statistics
import sys

sys.path.insert(0, "scripts")
import best_deck as b

# 最高デッキは Rust 版で先に出しておく（4コアで約11秒）:
# cargo run --release --locked -p best-deck -- --table 0 --tables 200 > best.csv
with open("best.csv", encoding="utf8") as f:
    best = {int(row["table"]): row for row in csv.DictReader(f)}


def by_points(colors):
    """取り方の例: 決めた色で唱えられる土地以外のカードのうち、点数が最も高いカードを取る。"""
    def choose(step, pack):
        ok = [i for i, c in enumerate(pack)
              if not b.TRAITS[c]["land"] and all(set(k) & set(colors) for k in b.TRAITS[c]["needs"])]
        return max(ok or range(len(pack)), key=lambda i: b.MODEL["cards"].get(b.CARDS[pack[i]]["name"], 0))
    return choose


gaps, failed = [], 0
for table in b.load_tables(0, 200):
    row = best[table.number]
    try:
        _, win = b.pool_deck(b.draft(table, by_points(row["colors"])))
    except ValueError:  # 組めない卓
        failed += 1
        continue
    gaps.append(float(row["winrate"]) - win)
error = statistics.stdev(gaps) / len(gaps) ** 0.5
print(f"最高デッキとの差 {statistics.mean(gaps):.2f}ポイント（標準誤差 {error:.2f}）、組めない卓 {failed}")
# 最高デッキとの差 3.60ポイント（標準誤差 0.14）、組めない卓 1
```

## 卓

- 卓は17Lands のドラフト1回です。`data/trk/packs.csv.gz` に、42手そろっていて矛盾のない55,514件（PremierDraft・ContenderDraft と TradDraft）を並べています。並べる順は、draft_id の順です。元CSVは時刻順なので、番号の近い卓が同じ時期に偏らないようにしています。17Lands の更新で増えた卓は、番号が変わらないように後ろに足します（[データの更新](../README.md#17lands-の新しいデータに更新する)）。0〜41,020は2026-12-08更新版にあった卓、41,021からは増えた卓です。
- 席0は17Lands の利用者で、各手番に見たパックと取ったカードが記録されています。ほかの7席は実際のプレイヤーです。そのピックは記録にありませんが、席0に回ってきたパックの中身に表れています。
- 3ラウンド×14手です。各ラウンドの1〜8手目は初めて見るパック、9〜14手目は1〜6手目のパックが8手後に戻ってきたものです。

## 取れるカード

- 各ラウンドの1〜8手目は、記録どおりのパックから1枚取れます。ほかの席のピックは、席0が何を取っても記録のまま変わらないものとします。
- 1〜6手目のパックは8手後に戻ってくるので、そのときにもう1枚取れます。戻ってくるパックは、初めに17Lands の利用者と同じカードを取れば記録どおりです。違うカードを取ったときは、記録のパックから、取ったカードを1枚除いたものとします。利用者が取ったカードはほかの席の誰かが代わりに取り、ほかの席のほかのピックは変わらない、とみなす近似です。
- 7・8手目のパックからは1枚だけです。
- 6手目に、14手目に戻ってくるはずの1枚を取ると、14手目には取れるカードがなく、`draft` のその手番は `None` になります。

8手後のパックの近似は、8手後のパックの本当の中身が分かる卓で確かめました。近似で探した最高デッキの推定勝率は、本当の中身で探した値と平均 −0.006ポイントしか違いませんでした（[実測のパックとの比較](../archive/best_deck_real_packs.md#8手後のパックの近似)）。

## 取り方を比べる

取ったカードから `pool_deck` で組んだデッキの推定勝率を、同じ卓どうしで比べます。卓によって取れるカードの良さが違い、推定勝率は卓ごとに大きくばらつくので（標準偏差は最高デッキで3.1ポイント、17Lands の利用者のピックで4.5ポイント）、卓ごとの差の平均で比べてください。

| 取り方 | 組めた卓 | 推定勝率の平均 | 最高デッキとの差 |
|---|---:|---:|---:|
| 最高デッキ | 100% | 69.7% | - |
| [先読み](pick.md)（候補ごとに残りのドラフトを試し、仕上がるデッキの推定勝率の平均が最も高いカードを取る。先のパックも最高デッキの色も使わない） | 99.95% | 66.5% | 3.2 |
| 最高デッキの主な色で唱えられる、土地以外で点数が最も高いカードを取る | 99.7% | 65.9% | 3.8 |
| 最高デッキの色を使わず、取ったカードで組める2色の価値（唱えられる土地以外のカードの点数の上位23枚の和と、色の組の点数）を最も上げるカードを取る（[先読みの仕組み](pick.md#仕組み)の3のルール） | 99.8% | 64.7% | 5.0 |
| 17Lands の利用者のピック | 98.9% | 59.3% | 10.4 |

卓0〜1999の結果です。

- **卓の数**: 2つの取り方の卓ごとの差は、上の表の点数で取る取り方と最高デッキで標準偏差2.0ポイント、点数で取る取り方と17Lands の利用者のピックで4.1ポイントでした。差の標準誤差は、200卓で0.1〜0.3ポイント、1000卓で0.06〜0.13ポイントです。
- **組めない卓**: `pool_deck` は、[条件](best_deck.md#デッキの条件)に合う40枚のデッキを組めないと `ValueError` を出します。17Lands の利用者のピックでも、卓0〜1999の1.2%で組めません。組めない卓を除いて比べると、組みにくい取り方ほど良い卓だけで比べることになります。組めない卓の数も並べて示すなど、扱いを決めてから比べてください。
- **最高デッキに迫る取り方**: 最高デッキとの差が0.5ポイント未満の取り方を比べるときは、探索の誤差が無視できません（[最高デッキの精度](best_deck.md#精度)）。

先のパックを知らない取り方で最も良いのは、今のところ[先読み](pick.md)です。最高デッキの色を知っている取り方よりも少し高くなりました。ほかの方式との比較は[ピックの方式の比較](../archive/pick_methods.md)に、手番ごとのピックの重み、無駄にできる手数、色を決める時期など、取り方を考えるときの目安は[ピックへの示唆](../archive/pick_insights.md)にあります。

## 使うときの注意

- [デッキ評価関数の注意](deck_winrate.md#使うときの注意)がそのまま当てはまります。
- **最高デッキとの差や、取り方どうしの差は、割り引いて読まなくてかまいません。** 最高デッキや点数を使う取り方は、評価関数が高めに見積もったカードを拾うおそれがあります。ドラフトの試合だけから推定した以前の評価関数で、使っていないシールドの試合を使って測り直したところ、差のうちカードの点数の分は、最高デッキと利用者のデッキで +7.6 に対して +8.3 ±1.1、点数で取る取り方と取得率で取る取り方で +1.8 に対して +2.0 ±0.6 で、どちらも縮みませんでした（[測り直した結果](../archive/best_deck_real_packs.md#寄せずに測り直した結果)）。
- **特殊な土地を取る取り方は、少し有利に出ます。** 評価関数は、デッキの色で使える異常現象の土地に +0.3〜+1.7 の点数を付けます。17Lands の利用者と同じに取り、デッキに入らなかったカードを取った手番だけパックの異常現象の土地に替えると、推定勝率は平均0.18ポイント上がります（卓0〜1999。点数が正の基本土地以外の土地なら0.67ポイント）。取り方どうしを比べるときは、取った特殊な土地の数も確かめてください（[特殊な土地とピックの評価](../archive/best_deck_decks.md#特殊な土地とピックの評価)）。
- **卓は17Lands の利用者が参加したドラフトだけです。** 17Lands の利用者は平均より勝率の高いプレイヤーが多いので、利用者のピックと最高デッキの差は、平均的なプレイヤーより小さめに出ていると考えられます。
- **ほかの席は、席0の取り方に反応しません。** 実際には、席0が回したカードを見て、下流の席の取り方が変わることがあります。8手後のパックも近似です（[取れるカード](#取れるカード)）。

## Rust から使う

`crates/best-deck` に、Python 版と同じ名前の関数があります。同じ卓、同じ取ったカードに対して、Python 版と同じ結果を出します（`pool_deck` は1回約0.02秒）。エラーは説明の文字列を `Err` で返します。

```rust
use best_deck::{data::{data, table}, draft, pool_deck, solve, winrate::color_bit};

let t = table(3)?; // 卓3
let (d, mask) = (data(), color_bit('B') | color_bit('R'));
// 例: 黒か赤で唱えられる土地以外のカードのうち、点数（色によらない点数）が最も高いカード（同じなら前のカード）。
let picks = draft::draft(&t, |_, pack| {
    let castable = |&i: &usize| {
        let traits = &d.traits[pack[i] as usize];
        !traits.land && traits.needs.iter().all(|(k, _)| k.bits & mask != 0)
    };
    let mut ok: Vec<usize> = (0..pack.len()).filter(castable).collect();
    if ok.is_empty() {
        ok = (0..pack.len()).collect();
    }
    let point = |i: usize| d.model.cards[pack[i] as usize].unwrap_or(0.0);
    ok.into_iter().reduce(|a, b| if point(b) > point(a) { b } else { a }).unwrap()
});
let picks: Vec<_> = picks.into_iter().flatten().collect(); // 取れるカードがない手番（None）を除く
let (deck, win) = pool_deck(&picks)?; // 取ったカードで組めるデッキ（基本土地を含む40枚のカードID）と推定勝率
let (_, human) = pool_deck(&t.picks)?; // 17Lands の利用者が取ったカードで組めるデッキ
let best = solve(t)?; // 卓3の最高デッキ。best.win が推定勝率
println!("推定勝率 {win:.1}%（17Lands の利用者 {human:.1}%、最高デッキ {:.1}%）", best.win);
```
