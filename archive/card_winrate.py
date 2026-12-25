"""単色カードを引いた試合の勝率を、主な色の2色の組ごとに調べる。

引数なし: 代表カードを archive/card_winrate.md に出力。引数にカード名（日本語または英語の一部）を渡すと表示のみ。
--deck を付けると、引いたかどうかを問わずデッキに採用した試合で集計して表示する。
"""
from collections import Counter, defaultdict
import json
from math import sqrt
from pathlib import Path
import sys

from color_cards import heterogeneity, label
from deck_stats import COLORS, DATA, PAIRS, ja, load, table

MIN_GAMES = 300


def hand(game):
    return set(map(int, game["hand"].split()))


def later(game):
    return set(map(int, game["drawn"].split())) - hand(game)


def seen(game):
    return hand(game) | later(game)


def played(game):
    return set(game["deck"]["ids"])


def measure(cards, games, select=seen):
    """select が返すカードについて、(組, カード) ごとの試合数、組平均との差、その標準誤差、採用枚数を返す。"""
    land = {i for i, c in enumerate(cards) if "Land" in c["type_line"]}
    # 腕前・形式・先後の影響を除いた勝敗を、ドラフト単位で集計する。
    sums = defaultdict(lambda: defaultdict(lambda: [0.0, 0]))
    base = defaultdict(lambda: [0.0, 0])
    for g in games:
        if g["main"] not in PAIRS:
            continue
        value = g["y"] - g["expected"]
        for i in select(g) - land:
            for cell in (sums[g["main"], i][g["draft_id"]], base[g["main"]]):
                cell[0] += value
                cell[1] += 1
    result = {}
    for (pair, i), drafts in sums.items():
        n = sum(c for _, c in drafts.values())
        mean = sum(s for s, _ in drafts.values()) / n
        # ドラフトが1つだけだと残差が0になるため、試合数の足りないものは使わない。
        if n >= MIN_GAMES:
            error = sqrt(sum((s - mean * c) ** 2 for s, c in drafts.values())) / n
            result[pair, i] = n, mean - base[pair][0] / base[pair][1], error
    return result


def adoption(cards, decks):
    counts, sizes = defaultdict(Counter), Counter()
    for d in decks:
        if d["main"] in PAIRS:
            counts[d["main"]].update(d["ids"])
            sizes[d["main"]] += 1
    return lambda pair, i: counts[pair][i] / sizes[pair]


def mana_values(cards, games):
    """マナ総量ごとに、組平均との差を引いた時期別に集計する。"""
    land = {i for i, c in enumerate(cards) if "Land" in c["type_line"]}
    bucket = [min(6, max(1, int(c["cmc"]))) for c in cards]
    games = [g for g in games if g["main"] in PAIRS]
    kinds = (("引いた試合", seen), ("初手にあった試合", hand), ("後から引いた試合", later), ("採用した全試合", played))
    rows = []
    for scope, allowed in (("全カード", lambda i: True), ("コモン", lambda i: cards[i]["rarity"] == "common")):
        for name, select in kinds:
            base = defaultdict(lambda: [0.0, 0])
            sums = defaultdict(lambda: [0.0, 0])
            for g in games:
                value = g["y"] - g["expected"]
                for i in select(g) - land:
                    cells = [base[g["main"]]]
                    if allowed(i):
                        cells.append(sums[bucket[i], g["main"], g["draft_id"]])
                    for cell in cells:
                        cell[0] += value
                        cell[1] += 1
            row = []
            for b in range(1, 7):
                drafts = [(s - base[p][0] / base[p][1] * n, n) for (k, p, _), (s, n) in sums.items() if k == b]
                total = sum(n for _, n in drafts)
                diff = sum(s for s, _ in drafts) / total
                row.append(f"{diff * 100:+.1f} ±{196 * sqrt(sum((s - diff * n) ** 2 for s, n in drafts)) / total:.1f}")
            rows.append((f"{scope}・{name}", *row))
    return table(("マナ総量", "0〜1", "2", "3", "4", "5", "6以上"), rows)


def rows_for(ids, color, cards, names, result, used):
    pairs = [p for p in PAIRS if color in p]
    rows = []
    for i in ids:
        cells = []
        for p in pairs:
            n, diff, error = result.get((p, i), (0, 0, 0))
            cells.append(f"{diff * 100:+.1f} ±{196 * error:.1f} ({used(p, i):.2f}枚)" if n else f"- ({used(p, i):.2f}枚)")
        values = [result[p, i][1:] for p in pairs if (p, i) in result]
        p_value = heterogeneity(values) if len(values) == 4 else None
        rows.append((label(cards, names, i, color), cards[i]["mana_cost"], *cells,
                     "-" if p_value is None else "<0.001" if p_value < 0.001 else f"{p_value:.3f}"))
    return table((f"{ja(color)}のカード", "コスト", *map(ja, pairs), "p値"), rows)


def report(cards, games, names, mono, result, used):
    out = ["# カードを引いた試合の勝率（色の組別）\n",
           "`python3 archive/card_winrate.py` で生成。カード名の一部を渡すと任意の単色カードを表示します"
           "（例 `python3 archive/card_winrate.py プラズマ連鎖`）。\n",
           "- 主な色が2色のデッキで、そのカードを初手または通常のドローで見た試合を集計（17LandsのGIH WRに近い値）。"
           "腕前・形式・先後の影響は除いています。\n"
           "- 数値は同じ組で引いた土地以外の全カードの平均との差（ポイント、±は95%信頼区間）。"
           "組自体の強さの差は含みません。カッコ内は1デッキあたりの採用枚数。\n"
           f"- {MIN_GAMES}試合未満は「-」。p値は「4組で差が等しい」という仮説のもので、多数のカードを調べているため"
           "0.05前後は偶然でも出ます。\n"
           "- 採用されなかったデッキの成績は分かりません。採用の少ない組では、合うデッキだけに入った結果です。\n",
           "- デッキに採用した全試合での集計は `--deck` を付けると表示します。引かなかった試合が半分ほど混ざるため、"
           "同じカードの差は小さく出ます。\n",
           "## 代表カード\n\n色ごとに規則で選択: 最初の2枚は4組すべてで採用の多いカード（最少の組の採用枚数順）、"
           "後の3枚は組による採用枚数の差が大きいカード（4組とも集計可能なもの）。\n"]
    for c, ids in mono.items():
        pairs = [p for p in PAIRS if c in p]
        full = [i for i in ids if all((p, i) in result for p in pairs)]
        common = sorted(full, key=lambda i: -min(used(p, i) for p in pairs))[:2]
        spread = sorted((i for i in full if i not in common),
                        key=lambda i: min(used(p, i) for p in pairs) - max(used(p, i) for p in pairs))[:3]
        out.append(rows_for(common + spread, c, cards, names, result, used))

    out.append("## 全単色カードの傾向\n")
    tested, significant, weights = 0, [], []
    for c, ids in mono.items():
        pairs = [p for p in PAIRS if c in p]
        for i in ids:
            if not all((p, i) in result for p in pairs):
                continue
            tested += 1
            p_value = heterogeneity([result[p, i][1:] for p in pairs])
            significant.append((p_value, c, i))
            high, low = max(pairs, key=lambda p: used(p, i)), min(pairs, key=lambda p: used(p, i))
            if used(high, i) >= 1.5 * used(low, i) and used(high, i) - used(low, i) >= 0.1:
                a, b = result[high, i], result[low, i]
                weights.append((a[1] - b[1], a[2] ** 2 + b[2] ** 2))
    significant.sort()
    strong = [(p, c, i) for p, c, i in significant if p * tested < 0.05]
    agree = sum(d > 0 for d, _ in weights)
    total = sum(1 / v for _, v in weights)
    gap, error = sum(d / v for d, v in weights) / total, sqrt(1 / total)
    out.append(f"- 4組とも{MIN_GAMES}試合以上ある{tested}枚のうち、組による差がp<0.05なのは"
               f"{sum(p < 0.05 for p, _, _ in significant)}枚（偶然なら約{tested * 0.05:.0f}枚）、"
               f"ボンフェローニ補正後も有意なのは{len(strong)}枚。\n"
               f"- 採用枚数に明確な差がある{len(weights)}枚では、最も採用の多い組のほうが最も少ない組より"
               f"平均{gap * 100:+.1f} ±{196 * error:.1f}ポイント。多い組のほうが高いのは{agree}枚。"
               "誤差はカードどうしを独立とみなした概算。\n")
    if strong:
        out.append("補正後も有意なカード:\n")
        for c in COLORS:
            ids = [i for _, color, i in strong if color == c]
            if ids:
                out.append(rows_for(ids, c, cards, names, result, used))
    out.append("## マナ総量による影響\n\n土地以外の全カード（多色・無色を含む）を、同じ組・同じ集計方法の平均と比べた差。"
               "マナ総量はカードに書かれた値で、軽減は反映しません。「後から引いた」は初手になかったカードです。\n")
    out.append(mana_values(cards, games))
    return "\n".join(out)


def main():
    cards, games, decks = load()
    names = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
    mono = {c: [i for i, card in enumerate(cards) if card["colors"] == [c]] for c in COLORS}
    queries = [a for a in sys.argv[1:] if a != "--deck"]
    deck = "--deck" in sys.argv
    result, used = measure(cards, games, played if deck else seen), adoption(cards, decks)
    if queries:
        for c, ids in mono.items():
            hits = [i for i in ids if any(q.lower() in f"{names[i]['name']} {cards[i]['name']}".lower() for q in queries)]
            if hits:
                print(rows_for(hits, c, cards, names, result, used))
        return
    text = report(cards, games, names, mono, result, used)
    if deck:
        text = "【--deck: デッキに採用した全試合で集計。以下の「引いた」「見た」は「採用した」と読み替え】\n\n" + text
    else:
        Path(__file__).with_suffix(".md").write_text(text, encoding="utf8", newline="\n")
    print(text)


if __name__ == "__main__":
    main()
