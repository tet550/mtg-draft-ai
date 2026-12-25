"""主な色が2色のデッキで、相方の色によって単色カードの採用が変わるかを調べる。

引数なし: archive/color_cards.md を生成。引数2つ（例 BR UR）: 共通する色の全カードの比較を表示。
"""
from collections import Counter
import json
from math import erfc, exp, pi, sqrt
from pathlib import Path
import random
import sys

from deck_stats import COLORS, DATA, PAIRS, ja, load, percent, read, table

ALPHA = 0.01
MIN_DIFF = 0.10
MIN_RATIO = 1.5


def summarize(decks, pools, ids):
    """カードごとの平均採用枚数・所持枚数・所持カードの採用率と、それぞれの標準誤差。"""
    n = len(decks)
    stats = {i: Counter() for i in ids}
    for deck in decks:
        used, pool = Counter(deck["ids"]), pools[deck["draft_id"]]
        for i in (used.keys() | pool.keys()) & stats.keys():
            d, p, s = used[i], pool[i], stats[i]
            # ピック記録と合わない少数のデッキでも採用率が100%を超えないようにする。
            m = min(d, p)
            s.update(d=d, dd=d * d, p=p, m=m, mm=m * m, mp=m * p, pp=p * p)
    result = {}
    for i, s in stats.items():
        mean = s["d"] / n
        keep = s["m"] / s["p"] if s["p"] else 0
        result[i] = {"mean": mean, "se": sqrt((s["dd"] / n - mean ** 2) / (n - 1)), "pool": s["p"] / n, "keep": keep,
                     "keep_se": sqrt(max(0, s["mm"] - 2 * keep * s["mp"] + keep ** 2 * s["pp"])) / s["p"]
                     if s["p"] else 0}
    return result


def heterogeneity(values):
    """4つの組の平均がすべて等しいという仮説のp値（自由度3のカイ二乗検定）。"""
    values = [(m, max(se, 1e-9)) for m, se in values]
    weight = sum(1 / se ** 2 for _, se in values)
    center = sum(m / se ** 2 for m, se in values) / weight
    x = sum(((m - center) / se) ** 2 for m, se in values)
    return erfc(sqrt(x / 2)) + sqrt(2 * x / pi) * exp(-x / 2)


def distance(a, b):
    """平均的なデッキどうしで入れ替わっている枚数。その色の総枚数の差も含む。"""
    return sum(abs(a[i]["mean"] - b[i]["mean"]) for i in a) / 2


def clear(low, high):
    return high - low >= MIN_DIFF and high >= MIN_RATIO * low


def prepare():
    cards, _, decks = load()
    names = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
    pools = {d["draft_id"]: Counter(map(int, d["picks"].split())) for d in read("drafts")}
    groups = {pair: [d for d in decks if d["main"] == pair] for pair in PAIRS}
    mono = {c: [i for i, card in enumerate(cards) if card["colors"] == [c]] for c in COLORS}
    return cards, names, pools, groups, mono


def label(cards, names, i, color):
    other = [c for c in cards[i]["color_identity"] if c != color]
    return f"{names[i]['name']} ({cards[i]['name']})" + (f" ※{ja(other)}" if other else "")


def report():
    cards, names, pools, groups, mono = prepare()
    tests = sum(map(len, mono.values()))
    stats = {(c, p): summarize(groups[p], pools, mono[c]) for c in COLORS for p in PAIRS if c in p}
    out = ["# 相方の色による採用カードの違い\n",
           "`python3 archive/color_cards.py` で生成。主な色が2色のデッキ"
           f"（{sum(map(len, groups.values())):,}個、タッチの有無は問わない）について、単色カードの採用を4つの組で比べます。"
           "2組の全カード比較は `python3 archive/color_cards.py BR UR` のように指定します。\n",
           "- 採用枚数は1デッキあたりの平均。\n"
           "- 所持時の採用率は、ピックしたカードのうちメインデッキに入れた割合。"
           "採用枚数の差がピック段階のものか、構築段階のものかを見分ける目安です。\n"
           f"- 有意は、4組の採用枚数が等しいという仮説を{tests}枚分のボンフェローニ補正後に{ALPHA:.0%}水準で棄却したもの。"
           "デッキ数が多く小さな差でも有意になるため、"
           f"最多と最少の差が{MIN_DIFF:.1f}枚以上かつ{MIN_RATIO}倍以上のものを「明確な差」とします。\n"
           "- ※はそのカードのテキストなどに含まれる他の色。\n"]
    summary, sections = [], []
    for c in COLORS:
        pairs = [p for p in PAIRS if c in p]
        by = {p: stats[c, p] for p in pairs}
        rows = []
        significant = 0
        for i in mono[c]:
            means = [by[p][i]["mean"] for p in pairs]
            if heterogeneity([(by[p][i]["mean"], by[p][i]["se"]) for p in pairs]) * tests >= ALPHA:
                continue
            significant += 1
            if clear(min(means), max(means)):
                rows.append((max(means) - min(means), i))
        summary.append((ja(c), len(mono[c]), significant, len(rows)))
        sections.append(f"## {ja(c)}\n\n1デッキあたりの{ja(c)}単色カード: " + "、".join(
            f"{ja(p)} {sum(v['mean'] for v in by[p].values()):.1f}枚" for p in pairs) + "\n")
        noise = {}
        for p in pairs:
            decks = groups[p][:]
            random.Random(0).shuffle(decks)
            half = len(decks) // 2
            noise[p] = distance(*(summarize(x, pools, mono[c]) for x in (decks[:half], decks[half:])))
        sections.append("平均的なデッキどうしで入れ替わっている枚数（対角は同じ組を無作為に半分に分けた場合で、偶然の差の目安）:\n")
        sections.append(table(("", *map(ja, pairs)), [
            (ja(a), *(f"({noise[a]:.1f})" if a == b else f"{distance(by[a], by[b]):.1f}" for b in pairs))
            for a in pairs]))
        sections.append("明確な差があるカード。各欄は採用枚数（所持時の採用率）。差の大きい順。\n")
        sections.append(table(("カード", *map(ja, pairs)), [
            (label(cards, names, i, c), *(f"{by[p][i]['mean']:.2f} ({percent(by[p][i]['keep'], 0)})" for p in pairs))
            for _, i in sorted(rows, reverse=True)]))
    out.append("## まとめ\n")
    out.append(table(("色", "単色カード", "有意", "うち明確な差"), summary))
    return "\n".join(out + sections)


def compare(a, b):
    cards, names, pools, groups, mono = prepare()
    shared = set(a) & set(b)
    if a not in groups or b not in groups or len(shared) != 1:
        raise SystemExit(f"1色を共有する2組を指定してください: {' '.join(PAIRS)}")
    c = shared.pop()
    x, y = (summarize(groups[p], pools, mono[c]) for p in (a, b))
    rows = []
    for i in mono[c]:
        u, v = x[i], y[i]
        diff, error = u["mean"] - v["mean"], sqrt(u["se"] ** 2 + v["se"] ** 2)
        p = min(1, erfc(abs(diff) / error / sqrt(2)) * len(mono[c])) if error else 1
        mark = "" if p >= ALPHA else "◎" if clear(*sorted((u["mean"], v["mean"]))) else "○"
        rows.append((diff, label(cards, names, i, c), *(f"{s['mean']:.2f}" for s in (u, v)),
                     f"{diff:+.2f} ±{1.96 * error:.2f}", mark, *(f"{s['pool']:.2f}" for s in (u, v)),
                     *(percent(s["keep"], 0) for s in (u, v))))
    print(f"{ja(a)} {len(groups[a]):,}デッキ、{ja(b)} {len(groups[b]):,}デッキ。◎有意で明確な差、○有意だが小さい差\n")
    print(table((f"{ja(c)}のカード", f"採用 {ja(a)}", f"採用 {ja(b)}", "差", "判定", f"所持 {ja(a)}", f"所持 {ja(b)}",
                 f"所持時採用率 {ja(a)}", f"所持時採用率 {ja(b)}"), [r[1:] for r in sorted(rows, reverse=True)]))


if __name__ == "__main__":
    if len(sys.argv) == 3:
        compare(*sys.argv[1:])
    else:
        text = report()
        Path(__file__).with_suffix(".md").write_text(text, encoding="utf8", newline="\n")
        print(text)
