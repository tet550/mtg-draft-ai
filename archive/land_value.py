"""土地1枚の価値を、同じデッキの中の引きの違いから計算し、archive/land_value.md に出力する（NumPyが必要）。"""
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
import random
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from deck_winrate import evaluate, features, land_terms, load_model, main_colors, traits
from fit_deck_winrate import KEPT, PAIRS, load, read, table
from land_draws import DECKS, HANDS, LANDS, MULLIGAN, WEIGHTS, opening_hands, states, win_rates

REPEATS = 40  # 誤差を求めるために、ドラフトを選び直して計算する回数
MULLIGANS = {"BO1": .12, "BO3": .40}  # 形式ごとの、土地が1枚多いとマリガンが減る分（全体は MULLIGAN）
POOLS = 1200  # 土地の枚数を選び直すドラフトの数
# 基本土地以外の土地の種類と、テキストの特徴
KINDS = {"タップインの2色土地（アンドリアなど）": "This land enters tapped.\n",
         "ライフ2点でアンタップの2色土地（血の墓所など）": "you may pay 2 life",
         "異常現象の土地（時間内異常現象など）": "Create a tapped Planet land token named New Planet",
         "ほかに土地が2枚あればアンタップの土地（Q連続体など）": "unless you control two or more other lands",
         "未踏領域": "Search your library for a basic land card, put it onto the battlefield tapped"}

CARDS, _, MODEL = load_model()
TRAITS = [traits(c) for c in CARDS]
LAND = np.array([k["land"] for k in TRAITS])
BASIC = {k["sources"]: i for i, (c, k) in enumerate(zip(CARDS, TRAITS)) if "Basic" in c["type_line"]}


def winrate(ids):
    return evaluate(ids, CARDS, MODEL)[0]


def best_by_lands(job):
    """実際のピックから、土地の枚数ごとに呪文と基本土地を選び直したときの、評価関数の値。デッキの平均マナ総量も返す。"""
    deck, picks = job
    colors = main_colors(deck, TRAITS)
    own = MODEL["colors"][colors]["cards"]
    points = [MODEL["cards"].get(c["name"], 0) + own.get(c["name"], 0) for c in CARDS]
    # 主な色だけで唱えられるカードと、実際に使ったカードを候補にする。
    spells = Counter(i for i in picks if all(set(s) & set(colors) for s in TRAITS[i]["needs"])) | Counter(deck)
    spells = {i: n for i, n in spells.items() if not LAND[i]}

    def swap(ids, more):
        """最もよい1枚の入れ替え。more は土地の枚数の増減。"""
        count = Counter(ids)
        low = sorted((i for i in count if not LAND[i]), key=lambda i: points[i])[:9]
        high = sorted((i for i in spells if spells[i] > count[i]), key=lambda i: -points[i])[:9]
        lands = [BASIC[c] for c in colors]
        held = [i for i in lands if count[i]]
        best = -np.inf, ids
        for takes, adds in {-1: [(held, high)], 0: [(low, high), (held, lands)], 1: [(low, lands)]}[more]:
            for take in takes:
                for add in adds:
                    if take != add:
                        new = list(ids)
                        new[new.index(take)] = add
                        best = max(best, (winrate(new), new))
        return best

    def improve(ids):
        """土地の枚数を変えずに、上がらなくなるまで入れ替える。"""
        value = winrate(ids)
        while (new := swap(ids, 0))[0] > value + 1e-6:
            value, ids = new
        return value, ids

    start = sum(LAND[deck])
    value, first = improve(deck)
    out = {start: value}
    for more in (-1, 1):
        lands, ids = start, first
        while DECKS[0] <= lands + more <= DECKS[-1]:
            lands += more
            out[lands], ids = improve(swap(ids, more)[1])
    return features(first, TRAITS)[3], *(out[n] for n in DECKS)


def effects(x, y, drafts):
    """x の各列が1増えるごとの y の差（ポイント）と95%誤差。同じドラフトの試合はまとめて誤差を計算する。"""
    inverse = np.linalg.inv(x.T @ x)
    slope = inverse @ (x.T @ y)
    error = np.stack([np.bincount(drafts, c * (y - x @ slope)) for c in x.T], 1) @ inverse
    return slope * 100, 196 * np.sqrt((error ** 2).sum(0))


def show(value, error):
    return f"{value:+.1f} ±{error:.1f}"


def main():
    rng = random.Random(0)
    games, decks, _ = load(["ドラフト"])
    count = np.array([np.bincount(ids, minlength=len(CARDS)) for ids in decks])
    average = np.array([features(ids, TRAITS)[3] for ids in decks])
    lands = count @ LAND
    known, own = [], []  # 評価関数の値から土地の枚数を除いた分と、呪文の点数の平均
    for ids in decks:
        value, parts, points = evaluate(ids, CARDS, MODEL)
        known.append(value - MODEL["average"] - next(p for name, p, _ in parts if name == "土地の枚数"))
        own.append(np.mean([points[i] for i in ids if not LAND[i]]))
    known, own = np.array(known), np.array(own)

    deck = np.array([g["deck"] for g in games])
    drafts = np.unique([g["draft_id"] for g in games], return_inverse=True)[1]
    best_of_3 = np.array([g["player"][0] == "TradDraft" for g in games])
    seen = [np.array((g["hand"] + " " + g["drawn"]).split(), int) for g in games]
    hand = np.array([LAND[list(map(int, g["hand"].split()))].sum() for g in games])
    state = states(games, decks, LAND)
    used = state >= 0
    again = np.random.default_rng(0).poisson(1, (REPEATS, drafts.max() + 1)).astype(float)
    again = np.concatenate([np.ones((1, again.shape[1])), again])

    def value(select, opening, mulligan):
        """平均的な呪文1枚の代わりに土地を入れたときの差（15枚目〜18枚目）を、カードの点数に直した値と95%誤差。"""
        m = select & used
        steps = np.diff(win_rates(state[m], again[:, drafts[m]], opening), axis=1)
        return steps[0] + mulligan + own[deck[m]].mean(), 1.96 * steps[1:].std(0)

    kept = np.array([KEPT[g["player"][1]] for g in games], float)
    result = np.array([g["y"] - g["expected"] for g in games])
    rest = result - kept * known[deck] / 100
    opening = opening_hands(state[used])
    names = [f"{high}未満" if not low else f"{low}以上" if high == 9 else f"{low}〜{high}" for low, high in zip(WEIGHTS, WEIGHTS[1:])]
    group = np.searchsorted(WEIGHTS, average, side="right") - 1
    rows, compare, start = [], [], []
    for k, name in enumerate(names):
        m = used & (group[deck] == k)
        v, e = value(m, opening, MULLIGAN)
        rows.append((name, f"{m.sum():,}", *map(show, v, e)))
        # 点数0の呪文と入れ替えたときの、16枚と17枚の差
        n = m & (kept > 0) & np.isin(lands[deck], (16, 17))
        x = np.column_stack([kept * (lands[deck] == 16), kept])[n]
        model = np.dot(MODEL["lands"][1:], land_terms(16, average[deck[m]].mean()))
        compare.append((name, show(-v[2], e[2]), f"{model:+.1f}", show(*(z[0] for z in effects(x, rest[n], drafts[n])))))
        n = m & (kept > 0) & np.isin(hand, HANDS)
        start.append((name, *map(show, *effects((kept[:, None] * (hand[:, None] == HANDS))[n], rest[n], drafts[n]))))
    rows.append(("全デッキ", f"{used.sum():,}", *map(show, *value(used, opening, MULLIGAN))))
    for name, m in (("BO1", ~best_of_3), ("BO3", best_of_3)):
        rows.append((name, f"{(m & used).sum():,}", *map(show, *value(m, opening_hands(state[m & used]), MULLIGANS[name]))))

    # 基本土地以外の土地: 同じデッキで土地を同じ枚数引いた試合どうしの、どの土地を引いたかの違いから、基本土地との差を求める。
    special = np.array([[text in c["oracle_text"] and k["land"] for text in KINDS.values()] for c, k in zip(CARDS, TRAITS)])
    found, total = np.array([special[ids].sum(0) for ids in seen]), np.array([LAND[ids].sum() for ids in seen])
    m = used & (kept > 0)
    chance = (total / lands[deck])[:, None] * (count @ special)[deck]
    per_copy = np.mean([len(ids) for ids, x in zip(seen, m) if x]) / 40  # 引いたときの差を、デッキに1枚入れたときの差に直す
    v, e = effects(((found - chance) * kept[:, None])[m], result[m], drafts[m])
    other = []
    for k, name in enumerate(KINDS):
        holders, change = np.flatnonzero(count @ special[:, k]), []
        for i in rng.sample(list(holders), 1000):
            basics = [c for c in decks[i] if c in BASIC.values()]
            if basics:
                new = list(decks[i])
                new[new.index(rng.choice([c for c in new if special[c, k]]))] = rng.choice(basics)
                change.append(winrate(decks[i]) - winrate(new))
        other.append((name, special[:, k].sum(), f"{len(holders):,}", show(v[k] * per_copy, e[k] * per_copy), f"{np.mean(change):+.1f}"))

    # 実際のピックで有利な枚数: ドラフトごとに最も多く使ったデッキから始めて、土地の枚数ごとに選び直す。
    picks = {d["draft_id"]: list(map(int, d["picks"].split())) for d in read("drafts")}
    played, most = Counter(g["deck"] for g in games), {}
    for g in games:
        if played[g["deck"]] > played[most.get(g["draft_id"])]:
            most[g["draft_id"]] = g["deck"]
    jobs = [(decks[k], picks[draft]) for draft, k in sorted(most.items())
            if len(decks[k]) == 40 and lands[k] in (16, 17) and main_colors(decks[k], TRAITS) in PAIRS]
    with Pool() as pool:
        chosen = np.array(pool.map(best_by_lands, rng.sample(jobs, POOLS), 10))
    value = chosen[:, 1:]
    right, best = np.array(DECKS)[value.argmax(1)], []
    for name, m in [(name, np.searchsorted(WEIGHTS, chosen[:, 0], side="right") - 1 == k) for k, name in enumerate(names)] + \
            [("全デッキ", value[:, 0] > 0)]:
        best.append((name, f"{m.sum():,}", *(f"{np.median(value[m, k] - value[m, 2]):+.1f}" for k in (0, 1, 3)),
                     *(f"{(right[m] == n).mean():.0%}" for n in DECKS)))
    loss = [(value.max(1) - value[:, k].max(1)).mean() for k in ([1], [2], [1, 2])]  # 16枚、17枚、よいほうを選んだときの損

    a, b, c = MODEL["lands"][1:]
    out = [
        "# 土地1枚の価値\n",
        "`python3 archive/land_value.py` で生成（NumPyが必要）。17Lands利用者の8人ドラフトから、土地15〜18枚の40枚デッキを使った"
        f" {used.sum():,}試合を集計しました。\n",
        "- 価値は、[評価関数](../docs/deck_winrate.md)のカードの点数と同じ単位です。例えば「17枚目の土地が −0.7」なら、"
        "その土地を −0.7点の呪文に替えても勝率は変わりません。デッキに入っている呪文の平均は約0点です。\n"
        "- 平均マナ総量は、土地以外のカードの平均です。\n"
        "- 勝率の差の単位はポイント、±は95%信頼区間（同じドラフトの試合をまとめて計算）です。\n",
        "## 分かったこと\n",
        "- **土地1枚の価値は、デッキが重いほど高くなります。** 17枚目の土地は、平均マナ総量2.6未満のデッキでは −1.6点、"
        "3.4以上では0点の呪文と同じ価値です。\n"
        "- **土地の枚数は、16枚か17枚の選択と考えて問題ありません。** 実際のピックから組み直すと、"
        f"{np.isin(right, (16, 17)).mean():.0%}のデッキでこのどちらかが有利でした。15枚か18枚が有利なデッキもありますが、"
        f"16枚と17枚のよいほうを選べば、損は平均 {loss[2]:.2f}ポイントしかありません。\n"
        "- **境目は、平均マナ総量3.3あたりです。** それより軽ければ16枚、重ければ17枚が有利です。"
        "BO3 では土地の価値が少し高く、境目は3.0あたりになります。\n"
        f"- **選び間違えても、差は大きくありません。** 有利な枚数と比べた損は、いつも16枚にすると平均 {loss[0]:.1f}ポイント、"
        f"いつも17枚にすると平均 {loss[1]:.1f}ポイントです。\n",
        "## 何枚目の土地かによる価値\n",
        "入れ替える呪文の点数がこの値より高ければ、土地を減らしたほうが有利です。\n",
        table(("平均マナ総量", "試合数", "15枚目", "16枚目", "17枚目", "18枚目"), rows),
        "土地を減らしたときにマリガンが増える分も含みます。土地1枚ごとに、BO1 は約0.1ポイント、BO3 は約0.4ポイントです。"
        "マリガンの割合は次のとおりで、1回のマリガンで、同じデッキの勝率は 15.8 ±0.8ポイント下がりました"
        "（2026-12-08版の元CSVの `num_mulligans` から集計。同梱データにはないため、この部分は自動では作り直しません）。\n",
        table(("形式", *(f"土地{n}枚" for n in DECKS)),
              [("BO1", "10.6% ±1.3", "10.5% ±0.3", "9.7% ±0.2", "7.9% ±1.6"),
               ("BO3", "21.4% ±4.7", "21.1% ±1.3", "18.5% ±0.6", "14.2% ±4.0")]),
        "### ほかの求め方との照合\n",
        "点数0の呪文と入れ替えたとき、16枚のデッキが17枚のデッキよりどれだけ勝ちやすいかです。"
        "「デッキどうしの比較」は、実際の16枚と17枚のデッキを、カードの点数などの影響を除いて比べた値です。"
        "16枚を選ぶ人やデッキの偏りを含み、誤差も大きめですが、重いほど16枚の有利が縮む傾向は一致しています。\n",
        table(("平均マナ総量", "引きの違いから", "評価関数", "デッキどうしの比較"), compare),
        "### 初手の土地の枚数と勝率\n",
        "軽いデッキでは土地2枚の初手のほうが4枚より勝ちやすく、重いデッキでは逆になります。数値は、平均的な試合との差です。\n",
        table(("平均マナ総量", *(f"土地{h}枚" for h in HANDS)), start),
        "## 実際のピックで有利な枚数\n",
        f"2色のデッキ（土地16〜17枚）を使った {POOLS:,}ドラフトで、土地を15〜18枚にして、枚数ごとに呪文と基本土地の配分を選び直しました。"
        "評価関数の値が上がらなくなるまで1枚ずつ入れ替えています。中の3列は17枚との差（中央値。プラスなら17枚より有利）、"
        "右の4列は、有利な枚数がそれぞれだったデッキの割合です。\n",
        table(("平均マナ総量", "デッキ数", "15枚", "16枚", "18枚", "15枚が有利", "16枚が有利", "17枚が有利", "18枚が有利"), best),
        "上の「何枚目の土地かによる価値」は平均的な土地の値ですが、実際に減らすのは影響の最も小さい基本土地です。"
        "そのため、価値の表から考えるより、土地の少ないほうが少し有利になります。\n",
        "## 基本土地以外の土地\n",
        "基本土地1枚をその土地に替えたときの差です。「引きの違いから」は、同じデッキで土地を同じ枚数引いた試合どうしの、"
        "どの土地を引いたかの違いから求めました。「評価関数」は、実際のデッキで替えたときの推定勝率の差です"
        "（色の出やすさと、土地の名前の種類によるシナジーを含む）。\n",
        table(("土地の種類", "種類数", "採用デッキ数", "引きの違いから", "評価関数"), other),
        "タップインの2色土地と未踏領域は、評価関数のほうが高めです。"
        "推定に使っていないドラフトとシールドの試合でデッキどうしを比べると、1枚ごとの実際と予測の差は、タップインの2色土地 −0.23 ±0.14、ライフ2点の2色土地 −0.29 ±0.28、"
        "異常現象の土地 +0.08 ±0.28、未踏領域 +0.05 ±0.33 でした。デッキどうしの比較でも、2色土地は少し高めです（[マナの評価の検査](mana_check.md#タップインの2色土地)）。\n",
        "## 計算のしくみ\n",
        "引くカードは無作為なので、同じデッキで土地を引いた試合と呪文を引いた試合の差が、土地と呪文の価値の差になります"
        "（`scripts/land_draws.py`）。\n",
        "1. 初手の土地の枚数、ドローした枚数、見た土地の枚数ごとに、試合が勝ち・負けで終わる割合を求めます。\n"
        "2. 次の1枚が土地である確率だけを、土地の枚数を変えたデッキのものに入れ替えて、勝率を計算し直します。\n"
        "3. マリガンが減る分を足します。これは平均的な呪文1枚と替えたときの差なので、その重さのデッキの呪文の平均点を足して、カードの点数に直します。\n",
        "評価関数では、この結果を次の式で使います。d は40枚換算の土地の枚数と17枚との差、m は平均マナ総量です。\n",
        f"土地の枚数の点数 = {MODEL['lands'][0]:+.2f} {a:+.2f} × d {b:+.2f} × d² {c:+.2f} × d × (m − 3)\n".replace("-", "−"),
        "色の出やすさやカードの点数も、土地の枚数につられて変わります。"
        "全部を合わせた変化が引きの違いから求めた値と合うように、重なる分を除いて式の値を決めています。\n",
        "### 確認したこと\n",
        "2026-12-08版のデータで確かめました。検証用のコードは残していません。\n",
        "- **模擬データ**: 腕前のばらつきと引く順番の影響を入れた、正解の分かっているデータでは、17枚目の価値の正解 +0.60 に対して"
        "計算は +0.61、15〜18枚目のどれも誤差0.02以内でした。占術などで引くカードを選べる影響を実際に近い強さで加えると、誤差は0.1以内でした。\n"
        "- **引きの無作為さ**: 占術や土地を探すカードがないデッキでは、引いた土地の割合が理論値と一致しました。"
        "全体では、土地サイクリングなどの影響で土地を約5%引きにくいため、その分を補正しています。\n"
        "- **腕前やデッキの強さ**: 3段階に分けて計算しても、17枚目の価値の違いは0.15以内でした。\n"
        "- **評価関数全体での変化**: 実際のデッキの土地と呪文を入れ替えて評価すると、引きの違いから求めた値との差は、"
        "15〜18枚で0.3ポイント以内、13〜20枚で1.0ポイント以内でした。\n"
        "- **評価関数の精度**: 土地の枚数をデッキどうしの比較から求めていた前の版と、当たり具合は変わりません"
        "（説明できた分散の差 +0.0 ±0.1）。\n"
        "- **同じドラフトの途中で16枚と17枚を入れ替えた1,186ドラフト**では、差は +0.0 ±2.9 で、試合が少なく確認できませんでした。\n"]
    Path(__file__).with_suffix(".md").write_text("\n".join(out), encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
