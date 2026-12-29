"""色の組ごとのクリーチャーの枚数・マナカーブと、勝率との関係を集計し、archive/creature_curve.md に出力する（NumPyが必要）。"""
from pathlib import Path
import re
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from deck_winrate import COLORS, evaluate, load_model, main_colors, traits
from fit_deck_winrate import COMBOS, KEPT, load, table

CURVE = ("1以下", "2", "3", "4", "5", "6以上")


def center(values, kept):
    return values - kept * (kept @ values) / (kept @ kept)


def effect(x, y, kept, drafts):
    """x が1増えるごとの勝率の差（ポイント）と95%誤差。同じドラフトの試合はまとめて誤差を計算する。"""
    x, y = center(kept * x, kept), center(y, kept)
    slope = x @ y / (x @ x)
    error = 1.96 * np.sqrt((np.bincount(drafts, x * (y - slope * x)) ** 2).sum()) / (x @ x)
    return f"{slope * 100:+.2f} ±{error * 100:.2f}"


def gap(y, kept, drafts):
    """勝率の差の平均（ポイント）と95%誤差。"""
    mean = y.sum() / kept.sum()
    error = 1.96 * np.sqrt((np.bincount(drafts, y - mean * kept) ** 2).sum()) / kept.sum()
    return f"{mean * 100:+.1f} ±{error * 100:.1f}"


def main():
    cards, _, model = load_model()
    games, decks, _ = load(["ドラフト"])
    kinds = [traits(c) for c in cards]
    land = np.array([k["land"] for k in kinds])
    creature = np.array(["Creature" in c["type_line"] for c in cards])
    # 戦闘に参加できるカード: クリーチャー、宇宙船、クリーチャー・トークンを出すカード
    fighter = creature | ~land & np.array(["Spacecraft" in c["type_line"] or bool(re.search(
        r"[Cc]reate[^.]*creature token", c["oracle_text"])) for c in cards])
    step = np.array([min(6, max(1, int(c["cmc"]))) for c in cards])
    count = np.array([np.bincount(ids, minlength=len(cards)) * 40 / len(ids) for ids in decks])
    curve = np.stack([count @ (~land & (step == k)) for k in range(1, 7)], 1)
    bodies = np.stack([count @ (creature & (step == k)) for k in range(1, 7)], 1)
    creatures, fighters = count @ creature, count @ fighter
    cheap, heavy = curve[:, :2].sum(1), curve[:, 4:].sum(1)
    average = count @ (~land * np.array([c["cmc"] for c in cards])) / (count @ ~land)

    # 評価関数の推定勝率から、マナカーブの分を除いた値
    known = []
    for ids in decks:
        winrate, parts, _ = evaluate(ids, cards, model)
        known.append(winrate - model["average"] - dict((name, p) for name, p, _ in parts)["マナカーブ"])
    deck = np.array([g["deck"] for g in games])
    kept = np.array([KEPT[g["player"][1]] for g in games], float)
    drafts = np.unique([g["draft_id"] for g in games], return_inverse=True)[1]
    rest = np.array([g["y"] - g["expected"] for g in games]) - kept * np.array(known)[deck] / 100
    main = [main_colors(ids, kinds) for ids in decks]
    group = np.array([c if c in COMBOS else "3色以上" for c in main])[deck]
    names = {c: "".join(COLORS[x] for x in c) + "単" * (len(c) == 1) for c in COMBOS} | {"3色以上": "3色以上"}

    spread = lambda v: f"{v.mean():.1f} ({np.percentile(v, 10):.0f}〜{np.percentile(v, 90):.0f})"
    shape, mana, slopes = [], [], []
    for key, name in names.items():
        m = group == key
        d, measured = deck[m], m & (kept > 0)
        shape.append((name, f"{m.sum():,}", spread(creatures[d]), spread(fighters[d]), f"{average[d].mean():.2f}",
                      spread(cheap[d]), spread(heavy[d])))
        mana.append((name, *(f"{a:.1f} ({b:.1f})" for a, b in zip(curve[d].mean(0), bodies[d].mean(0)))))
        slopes.append((name, *(effect(v[deck[measured]], rest[measured], kept[measured], drafts[measured])
                               if measured.sum() >= 1000 else "-" for v in (creatures, cheap, heavy))))

    def bins(values, edges, select):
        cells = []
        for low, high in zip(edges, edges[1:]):
            m = select & (kept > 0) & (values[deck] >= low) & (values[deck] < high)
            cells.append(gap(rest[m], kept[m], drafts[m]) if m.sum() >= 300 else "-")
        return cells

    colors = np.array(main)[deck]
    has = lambda c: np.char.find(colors, c) >= 0
    few = np.char.str_len(colors) <= 2
    everyone = np.ones(len(games), bool)
    kind = (("全デッキ", everyone), ("赤を含み、緑を含まない", few & has("R") & ~has("G")),
            ("緑を含み、赤を含まない", few & has("G") & ~has("R")), ("赤緑", colors == "RG"),
            ("白青・白黒・青黒と、白・青・黒の単色", few & ~has("R") & ~has("G")), ("3色以上", ~few))
    out = ["# 色の組ごとのクリーチャーの枚数とマナカーブ\n",
           "`python3 archive/creature_curve.py` で生成（NumPyが必要）。17Lands利用者の8人ドラフト"
           f" {len(games):,}試合を、使われたデッキで集計しました。\n",
           "- 枚数は40枚換算。カッコ内は、少ないほうと多いほうの1割ずつを除いた範囲です。\n"
           "- 「戦闘に参加できるカード」は、クリーチャー、宇宙船、クリーチャー・トークンを出すカードです。\n"
           "- 勝率の差は、腕前・形式・先後と、[評価関数](../docs/deck_winrate.md)のマナカーブ以外の要素"
           "（カードの点数、色の出やすさ、土地の枚数など）の影響を除いた値です。"
           "単位はポイント、±は95%信頼区間（同じドラフトの試合をまとめて計算）。\n",
           "## 分かったこと\n",
           "- **クリーチャーの枚数は、勝率にほとんど影響しません。** 平均は青赤の12枚から赤緑・白緑・黒緑・白黒の15枚まで違いますが、"
           "カードの点数などが同じデッキどうしなら、枚数による差は、白青のほかは誤差の範囲です。\n"
           "- **5マナ以上のカードの影響は、色によって違います。** 赤を含むデッキは、少ないほうが勝率が高くなります。"
           "赤を含まないデッキでは、多くても少なくても、差は誤差の範囲です。\n"
           "- 2マナ以下のカードは、白青・青赤・黒赤では、多いほうが勝率が少し高くなります。ほかの組では、差は誤差と同じか、それより小さい値です。\n",
           "## デッキの構成\n",
           table(("主な色", "試合数", "クリーチャー", "戦闘に参加できるカード", "平均マナ総量", "2マナ以下", "5マナ以上"), shape),
           "### マナ総量ごとの枚数\n\n土地以外の全カード。カッコ内はそのうちのクリーチャー。\n",
           table(("主な色", *CURVE), mana),
           "## 勝率との関係\n\n1枚多いごとの勝率の差。1,000試合未満は「-」。\n",
           table(("主な色", "クリーチャー", "2マナ以下", "5マナ以上"), slopes),
           "### 5マナ以上の枚数ごとの差\n\n300試合未満は「-」。\n"]
    edges = [0, .5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 41]
    out.append(table(("主な色", *map("{}枚".format, range(8)), "8枚以上"),
                     [(name, *bins(heavy, edges, m)) for name, m in kind]))
    out.append("### クリーチャーの枚数ごとの差\n")
    edges = [0, 9.5, 11.5, 13.5, 15.5, 17.5, 19.5, 41]
    out.append(table(("主な色", "9枚以下", "10〜11枚", "12〜13枚", "14〜15枚", "16〜17枚", "18〜19枚", "20枚以上"),
                     [(name, *bins(creatures, edges, m)) for name, m in kind]))
    Path(__file__).with_suffix(".md").write_text("\n".join(out), encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
