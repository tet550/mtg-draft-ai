"""デッキの勝率・色分布・タッチの利用状況を集計し、data/trk/deck_stats.md に出力する。"""
from collections import Counter, defaultdict
import csv
import gzip
import json
from math import sqrt
from pathlib import Path
import re

DATA = Path(__file__).resolve().parents[1] / "data/trk"
COLORS = {"W": "白", "U": "青", "B": "黒", "R": "赤", "G": "緑"}
PAIRS = ["WU", "UB", "BR", "RG", "WG", "WB", "UR", "BG", "WR", "UG"]


def read(table):
    with gzip.open(DATA / f"{table}.csv.gz", "rt", encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def ja(colors):
    return "".join(COLORS[c] for c in colors)


def percent(value, digits=1):
    return f"{value * 100:.{digits}f}%"


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|---|" + "---:|" * (len(header) - 1)]
    return "\n".join(lines + ["| " + " | ".join(map(str, row)) + " |" for row in rows]) + "\n"


def margin(games, residual):
    """同じドラフトの試合は独立でないため、ドラフト単位でまとめた95%誤差。"""
    sums = Counter()
    for g in games:
        sums[g["draft_id"]] += residual(g)
    return 1.96 * sqrt(sum(v * v for v in sums.values()))


def rate(games):
    p = sum(g["y"] for g in games) / len(games)
    return p, margin(games, lambda g: g["y"] - p) / len(games)


def adjusted(games, overall):
    """腕前と形式が同じ試合の平均勝率を基準にした差を、全体勝率に足した値。"""
    d = sum(g["y"] - g["expected"] for g in games) / len(games)
    return overall + d, margin(games, lambda g: g["y"] - g["expected"] - d) / len(games)


def compare(treated, control):
    """形式・腕前・主な色が同じ試合どうしで比べた勝率差。"""
    strata = defaultdict(lambda: ([], []))
    for side, games in enumerate((control, treated)):
        for g in games:
            strata[(*g["player"], g["main"])][side].append(g)
    total = diff = 0
    residuals = {}
    for c, t in strata.values():
        if not c or not t:
            continue
        pc, pt = (sum(g["y"] for g in x) / len(x) for x in (c, t))
        total += len(c) * len(t) / (len(c) + len(t))
        diff += len(c) * len(t) / (len(c) + len(t)) * (pt - pc)
        for g in t:
            residuals[id(g)] = (g["y"] - pt) * len(c) / (len(c) + len(t))
        for g in c:
            residuals[id(g)] = (pc - g["y"]) * len(t) / (len(c) + len(t))
    return diff / total, margin(treated + control, lambda g: residuals.get(id(g), 0)) / total


def show(result, digits=1):
    return f"{percent(result[0], digits)} ±{result[1] * 100:.{digits}f}"


def points(result):
    return f"{result[0] * 100:+.1f} ±{result[1] * 100:.1f}"


def load():
    cards = json.loads((DATA / "cards.json").read_text(encoding="utf8"))
    # 混成マナはどちらの色でも払えるため、必要な色には数えない。
    needs = [set(re.findall("[WUBRG]", re.sub(r"\{[^}]*/[^}]*\}", "", c["mana_cost"]))) for c in cards]
    decks = {}
    for d in read("decks"):
        ids = list(map(int, d["cards"].split()))
        splash = set(d["splash_colors"])
        decks[d["draft_id"], d["build_index"]] = {
            "draft_id": d["draft_id"], "ids": ids,
            "main": d["main_colors"], "splash": d["splash_colors"], "games": 0,
            "cards": [i for i in ids if needs[i] & splash],
            "basics": sum("Basic" in cards[i]["type_line"] and cards[i]["produced_mana"][0] in splash for i in ids),
            "duals": sum("Land" in cards[i]["type_line"] and "Basic" not in cards[i]["type_line"]
                         and bool(set(cards[i].get("produced_mana", ())) & splash) for i in ids),
        }
    drafts = {d["draft_id"]: d for d in read("drafts")}
    games, strata = [], defaultdict(lambda: [0, 0])
    for g in read("games"):
        draft, deck = drafts[g["draft_id"]], decks[g["draft_id"], g["build_index"]]
        deck["games"] += 1
        player = (draft["event_type"], draft["player_games"], draft["player_win_rate"])
        game = g | {"y": int(g["won"]), "event": draft["event_type"], "player": player, "deck": deck,
                    "main": deck["main"], "splash": deck["splash"]}
        games.append(game)
        strata[player][0] += game["y"]
        strata[player][1] += 1
    for g in games:
        g["expected"] = strata[g["player"]][0] / strata[g["player"]][1]
    # 1ドラフト1デッキ。最も多く使った構成（同数なら後の構成）を代表とする。
    chosen = {}
    for (draft, build), deck in decks.items():
        key = deck["games"], int(build)
        if draft not in chosen or key > chosen[draft][0]:
            chosen[draft] = key, deck
    return cards, games, [deck for _, deck in chosen.values()]


def report(cards, games, decks):
    overall = rate(games)[0]
    count = len(decks)
    out = ["# TRK デッキ勝率の集計\n",
           "`python3 scripts/deck_stats.py` で生成。17Lands利用者の8人ドラフト"
           f"（{count:,}デッキ、{len(games):,}試合）が対象です。\n",
           "- 勝率は試合単位。±は95%信頼区間（同じドラフトの試合をまとめて計算）。"
           "デッキ数は1ドラフトにつき最も多く使った構成1つを数えます。\n"
           "- 補正勝率は、形式と17Landsのプレイヤー区分（試合数・勝率）が同じ試合の平均との差を全体勝率に足した値です。"
           "色ごとの使い手の腕前の偏りを除きます。"
           "プレイヤー勝率には集計対象の試合も含まれるため、差はやや小さめに出る可能性があります。\n"
           "- 色は17Landsの判定。その色のカードがおおむね4枚以上なら主な色、1〜3枚ならタッチ色です。\n"]

    out.append("## 全体勝率\n")
    rows = [("全体", games)]
    rows += [(label, [g for g in games if g["event"] == e]) for e, label in
             (("PremierDraft", "Premier (BO1)"), ("ContenderDraft", "Contender (BO1)"), ("TradDraft", "Trad (BO3)"))]
    rows += [("先攻", [g for g in games if g["on_play"] == "1"]), ("後攻", [g for g in games if g["on_play"] == "0"])]
    out.append(table(("区分", "試合数", "勝率"), [(n, f"{len(x):,}", show(rate(x))) for n, x in rows]))

    out.append("## 主な色の数\n")
    rows = []
    for label, test in (("1色", lambda n: n == 1), ("2色", lambda n: n == 2), ("3色", lambda n: n == 3),
                        ("4色以上", lambda n: n >= 4)):
        x = [g for g in games if test(len(g["main"]))]
        n = sum(test(len(d["main"])) for d in decks)
        rows.append((label, f"{n:,}", percent(n / count), show(rate(x)), show(adjusted(x, overall))))
    out.append(table(("主な色", "デッキ数", "割合", "勝率", "補正勝率"), rows))

    out.append("## 色ごと\n\n主な色に含むデッキの集計。複数の色に重複して数えます。\n")
    rows = []
    for c in COLORS:
        x = [g for g in games if c in g["main"]]
        rows.append((ja(c), percent(sum(c in d["main"] for d in decks) / count),
                     percent(sum(c in d["splash"] for d in decks) / count), show(rate(x)), show(adjusted(x, overall))))
    out.append(table(("色", "主な色の割合", "タッチの割合", "勝率（主な色）", "補正勝率"), rows))

    header = ("主な色", "デッキ数", "割合", "勝率", "補正勝率", "タッチあり")

    def combos(keys):
        rows = []
        for key in keys:
            x, d = [g for g in games if g["main"] == key], [d for d in decks if d["main"] == key]
            rows.append((adjusted(x, overall), key, x, d))
        return [(ja(key), f"{len(d):,}", percent(len(d) / count), show(rate(x)), show(a),
                 percent(sum(bool(v["splash"]) for v in d) / len(d)))
                for a, key, x, d in sorted(rows, key=lambda r: -r[0][0])]

    out.append("## 単色\n\n主な色が1色のデッキ。\n")
    rows = []
    for label, test in [(ja(c), lambda d, c=c: d["main"] == c) for c in COLORS] + [
            ("全色・タッチなし", lambda d: len(d["main"]) == 1 and not d["splash"]),
            ("全色・タッチあり", lambda d: len(d["main"]) == 1 and bool(d["splash"]))]:
        x, d = [g for g in games if test(g["deck"])], [d for d in decks if test(d)]
        rows.append((label, f"{len(d):,}", f"{len(x):,}", show(rate(x)), show(adjusted(x, overall)),
                     percent(sum(bool(v["splash"]) for v in d) / len(d))))
    out.append(table(("主な色", "デッキ数", "試合数", "勝率", "補正勝率", "タッチあり"), rows))

    out.append("## 2色の組み合わせ\n\n補正勝率順。タッチの有無は問いません。\n")
    out.append(table(header, combos(PAIRS)))
    out.append("## 3色の組み合わせ\n\n3色とも主な色のデッキ。補正勝率順。\n")
    out.append(table(header, combos({d["main"] for d in decks if len(d["main"]) == 3})))

    two = [g for g in games if len(g["main"]) == 2]
    base = [g for g in two if not g["splash"]]
    decks2 = [d for d in decks if len(d["main"]) == 2]
    out.append("## タッチの利用状況\n\n主な色が2色のデッキだけを集計。"
               "「なしとの差」は、形式・プレイヤー区分・主な色が同じタッチなしデッキとの勝率差（ポイント）です。\n")

    def splash_rows(groups):
        rows = []
        for label, test in groups:
            x, d = [g for g in two if test(g["deck"])], [d for d in decks2 if test(d)]
            diff = "-" if not x[0]["splash"] else points(compare(x, base))
            rows.append((label, f"{len(d):,}", percent(len(d) / len(decks2)), show(rate(x)), diff))
        return rows

    out.append("### タッチした色の数\n")
    out.append(table(("区分", "デッキ数", "割合", "勝率", "なしとの差"), splash_rows([
        ("なし", lambda d: not d["splash"]), ("1色", lambda d: len(d["splash"]) == 1),
        ("2色", lambda d: len(d["splash"]) == 2), ("3色", lambda d: len(d["splash"]) == 3)])))
    one = [d for d in decks2 if len(d["splash"]) == 1]
    out.append("### タッチの枚数\n\n1色だけタッチしたデッキ。混成マナのみのカードは数えません。\n")
    out.append(table(("枚数", "デッキ数", "割合", "勝率", "なしとの差"), splash_rows([
        (f"{n}枚", lambda d, n=n: len(d["splash"]) == 1 and len(d["cards"]) == n) for n in (1, 2, 3)])))
    out.append("### タッチ色を出せる土地\n\n1色だけタッチしたデッキの平均枚数。\n")
    out.append(table(("タッチの枚数", "基本土地", "その他の土地"), [
        (f"{n}枚", *(f"{sum(d[k] for d in x) / len(x):.2f}" for k in ("basics", "duals")))
        for n in (1, 2, 3) for x in [[d for d in one if len(d["cards"]) == n]]]))

    out.append("### 色の組み合わせごと\n")
    rows = []
    for key in PAIRS:
        d = [d for d in decks2 if d["main"] == key]
        x = [g for g in two if g["main"] == key]
        yes, no = [g for g in x if g["splash"]], [g for g in x if not g["splash"]]
        split = Counter(v["splash"] for v in d if len(v["splash"]) == 1)
        share = "、".join(f"{ja(c)}{percent(n / len(d), 0)}" for c, n in split.most_common())
        rows.append((sum(bool(v["splash"]) for v in d) / len(d), ja(key), share, show(rate(no)), show(rate(yes)),
                     points(compare(yes, no))))
    out.append(table(("主な色", "タッチあり", "1色タッチの内訳", "なしの勝率", "ありの勝率", "なしとの差"),
                     [(k, percent(p, 0), *rest) for p, k, *rest in sorted(rows, reverse=True)]))

    out.append("### よくタッチされるカード\n\n1色だけタッチしたデッキでの採用率。上位15枚。\n")
    names = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
    used = Counter(i for d in one for i in set(d["cards"]))
    out.append(table(("カード", "コスト", "レアリティ", "採用率", "そのデッキの勝率"), [
        (f"{names[i]['name']} ({cards[i]['name']})", cards[i]["mana_cost"], cards[i]["rarity"],
         percent(n / len(one)), show(rate([g for g in two if len(g["splash"]) == 1 and i in g["deck"]["cards"]])))
        for i, n in used.most_common(15)]))
    return "\n".join(out)


if __name__ == "__main__":
    text = report(*load())
    (DATA / "deck_stats.md").write_text(text, encoding="utf8", newline="\n")
    print(text)
