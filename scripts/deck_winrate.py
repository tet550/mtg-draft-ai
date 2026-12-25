"""デッキリストから勝率を推定する。--fit は点数を推定し直して data/trk/deck_model.json に出力する（NumPyが必要）。"""
import argparse
from collections import Counter
from functools import lru_cache
import json
from math import comb
from pathlib import Path
import re
import sys
import zlib

from deck_stats import DATA, PAIRS, ja, load, table

MODEL = DATA / "deck_model.json"
# テーマ名: (見返りになるカードのテキスト, 素材になるカードの条件, 素材を枚数で数えるか名前の種類で数えるか)
THEMES = {
    "アーティファクト・クリーチャー": (
        r"[Aa]rtifact creatures? (you control|spell|card)|for artifact creatures|nonartifact creature"
        r"|nontoken artifact you control",
        lambda kind, text: "Artifact" in kind and "Creature" in kind
        or re.search(r"[Cc]reate[^.]*artifact creature token", text), "枚"),
    "クリーチャーでない呪文": (
        r"[Ww]henever (you|a player) casts? a noncreature|cast a noncreature spell this turn",
        lambda kind, text: "Creature" not in kind and "Land" not in kind, "枚"),
    "クリンゴン": (
        r"Klingon you control|sacrificed a Klingon|Target Klingon",
        lambda kind, text: "Klingon" in kind or "Klingon Warrior creature token" in text, "枚"),
    # モードを選ぶとジレンマに直面する。選択肢は「•」で始まる。
    "ジレンマ": (r"dilemma", lambda kind, text: "•" in text, "枚"),
    "ストレンジ・ニュー・ワールド": (r"differently named lands", lambda kind, text: "Land" in kind, "種類"),
}
# プレイヤーの勝率区分にはそのドラフト自身の結果も含まれるため、試合数の少ない人ほどデッキの差が薄まる。
# 試合数の区分ごとの、薄まらずに残る割合（1 - 1ドラフトの試合数 / 区分の平均試合数）。
KEPT = {"1": 0, "5": .22, "10": .72, "50": .88, "100": .96, "500": 1}
# カードの点数を0へ寄せる強さ。試合数の少ないカードほど強く効く。
# 1試合の勝敗の分散 ÷ 点数の本当のばらつき（ドラフトを半分に分けて別々に推定した点数の共分散）から決めた。
SHRINK = {"common": 2000, "uncommon": 600, "rare": 240, "mythic": 240}
COMBOS = PAIRS + list("WUBRG")  # 色ごとの補正をする組: 2色10組と単色。3色以上は、補正しても予測が改善しない
CARD_SHRINK, COMBO_SHRINK = 6000, 1000  # 色の組ごとの、カードの点数のずれと、組全体の差を0へ寄せる強さ
LATE = 5  # 色マナがそろうのを、マナ総量のターンの何ターン後まで待つか


def traits(card):
    """カードの性質: 土地か、出せる色、必要な色マナ、テーマの見返り・素材か。"""
    kind, land = card["type_line"], "Land" in card["type_line"]
    text = re.sub(r"\([^)]*\)", "", card["oracle_text"])
    # 生み出すトークンの能力（引用符の中）は、その土地自身が出せる色に数えない。
    mana = re.sub(r'"[^"]*"', "", card["oracle_text"])
    if "Add one mana of any color" in mana or "earch your library for a basic land" in mana:
        sources = "WUBRG"
    else:
        sources = "".join(re.findall("[WUBRG]", "".join(re.findall(r"\{T\}: Add ([^.]*)\.", mana))))
    symbols = ("".join(re.findall("[WUBRG]", s)) for s in re.findall(r"\{[^}]+\}", card["mana_cost"]))
    return {"land": land, "sources": sources, "needs": Counter(filter(None, symbols)), "turn": max(1, int(card["cmc"])),
            "payoff": [bool(re.search(p, text)) for p, _, _ in THEMES.values()],
            "member": [bool(m(kind, text)) for _, m, _ in THEMES.values()]}


@lru_cache(None)
def short(size, sources, draws, need):
    """draws枚引いて、sources枚ある色源が need枚に届かない確率。"""
    return sum(comb(sources, k) * comb(size - sources, draws - k) for k in range(need)) / comb(size, draws)


def main_colors(ids, cards):
    """主な色: その色のマナ（混成を除く）を必要とするカードが4枚以上ある色。17Landsの区分と99.6%一致する。"""
    count = Counter(color for i in ids for color in cards[i]["needs"] if len(color) == 1)
    return "".join(c for c in "WUBRG" if count[c] >= 4)


def features(ids, cards):
    """色マナが遅れてもそろわず出せない見込みの枚数、40枚換算の土地の枚数、テーマごとの見返りと素材の枚数。"""
    size, count = len(ids), Counter(ids)
    lands = [(set(cards[i]["sources"]), n) for i, n in count.items() if cards[i]["land"]]
    stuck = 0
    for i, n in count.items():
        castable = 1
        for colors, need in cards[i]["needs"].items():
            sources = sum(m for s, m in lands if s & set(colors))
            castable *= 1 - short(size, sources, min(size, 7 + LATE + cards[i]["turn"]), need)
        stuck += n * (1 - castable)
    themes = []
    for k, (_, _, unit) in enumerate(THEMES.values()):
        themes.append(sum(n for i, n in count.items() if cards[i]["payoff"][k]))
        themes.append(sum(1 if unit == "種類" else n for i, n in count.items() if cards[i]["member"][k]))
    # 14枚以下と19枚以上は試合が少ないため、15枚・18枚と同じ扱いにする。
    return [stuck, min(18, max(15, sum(n for _, n in lands) * 40 / size)), *themes]


def fit():
    import numpy as np

    cards, games, _ = load()
    kinds = [traits(c) for c in cards]
    decks = list({id(g["deck"]): g["deck"] for g in games}.values())
    index = {id(d): n for n, d in enumerate(decks)}
    deck = np.array([index[id(g["deck"])] for g in games])
    result = np.array([g["y"] - g["expected"] for g in games])
    drafts = np.unique([g["draft_id"] for g in games], return_inverse=True)[1]
    fold = np.array([zlib.crc32(g["draft_id"].encode()) % 10 for g in games])
    kept = np.array([KEPT[g["player"][1]] for g in games], np.float32)

    # カードは「引いた枚数」、デッキ全体の要素は「デッキの値」を説明に使う。基本土地には点数を付けない。
    scored = [i for i, c in enumerate(cards) if "Basic" not in c["type_line"]]
    size = len(scored)
    drawn = [list(map(int, (g["hand"] + " " + g["drawn"]).split())) for g in games]
    total = np.array(list(map(len, drawn)))
    seen = np.zeros((len(games), len(cards)), np.float32)
    np.add.at(seen, (np.repeat(np.arange(len(games)), total), np.concatenate(drawn)), 1)
    count = np.array([np.bincount(d["ids"], minlength=len(cards)) / len(d["ids"]) for d in decks])[:, scored]
    raw = np.array([features(d["ids"], kinds) for d in decks])
    # 主な色の組の番号。補正をしないデッキは、まとめて最後の番号にする。
    combo = np.array([(COMBOS + [colors]).index(colors) for colors in (main_colors(d["ids"], kinds) for d in decks)])
    played = np.bincount(deck)
    payoff, member = raw[:, 2::2], raw[:, 3::2]
    typical = (played @ (payoff * member)) / (played @ payoff)  # 見返りを採用したデッキの、素材の平均枚数
    center = np.average(raw[:, :2], axis=0, weights=played)
    whole = np.column_stack([raw[:, :2] - center, payoff * (member - typical)])
    # 最後の列は色の組ごとの定数。
    x = np.column_stack([seen[:, scored], whole[deck].astype(np.float32), kept]) * kept[:, None]

    # 見た枚数・そのうちの土地・先後が同じ試合どうしで比べ、引きの偏りや試合の長さの影響を除く。
    land_seen = seen[:, [k["land"] for k in kinds]].sum(1).astype(int)
    cells = [np.clip(total, 9, 26), np.minimum(land_seen, 12), [int(g["on_play"]) for g in games]]
    cell = np.unique(np.stack(cells), axis=1, return_inverse=True)[1].ravel()
    order = np.argsort(cell, kind="stable")
    starts = np.flatnonzero(np.r_[True, np.diff(cell[order]) > 0])
    weight = np.maximum(np.bincount(cell, kept ** 2), 1e-9)
    means = np.add.reduceat(x[order] * kept[order, None], starts) / weight[:, None].astype(np.float32)
    x -= means[cell] * kept[:, None]
    x[:, -1] = kept
    y = result - kept * (np.bincount(cell, kept * result) / weight)[cell]

    width = x.shape[1]
    gram, cross = np.zeros((10, len(COMBOS) + 1, width, width)), np.zeros((10, len(COMBOS) + 1, width))
    for k, p in np.ndindex(cross.shape[:2]):
        m = (fold == k) & (combo[deck] == p)
        part = x[m].astype(float)
        gram[k, p], cross[k, p] = part.T @ part, part.T @ y[m]
    penalty = np.r_[[SHRINK[cards[i]["rarity"]] for i in scored], np.ones(whole.shape[1])]
    own = np.r_[:size, width - 1]  # 色の組ごとに推定する列（カードと定数）
    own_penalty = np.diag(np.r_[np.full(size, CARD_SHRINK), COMBO_SHRINK])
    draw = total.mean()
    usual = np.average(count, axis=0, weights=played)
    value = np.column_stack([draw * (count - usual), whole, np.ones(len(decks))])

    def solve(columns, by_combo=False, without=None):
        """全デッキ共通の点数と、それで説明しきれずに残った色の組ごとの差（0へ強く寄せる）。"""
        use = [k for k in range(10) if k != without]
        a, b = gram[use].sum(0), cross[use].sum(0)
        common, extra = np.zeros(width), np.zeros((len(COMBOS) + 1, width))
        common[:columns] = np.linalg.solve(a.sum(0)[:columns, :columns] + np.diag(penalty[:columns]),
                                           b.sum(0)[:columns])
        for p, colors in enumerate(COMBOS if by_combo else ()):
            if len(colors) == 1:  # 単色は試合が少ないため、その色を含む2色4組の平均を出発点にする
                extra[p] = extra[[k for k, pair in enumerate(PAIRS) if colors in pair]].mean(0)
            rest = b[p] - a[p] @ (common + extra[p])
            extra[p, own] += np.linalg.solve(a[p][np.ix_(own, own)] + own_penalty, rest[own])
        return common, extra

    def score(common, extra):
        return value @ common + (value * extra[combo]).sum(1)

    # 推定に使っていないドラフトでの当たり具合。区分の偏りが小さい50試合以上のプレイヤーで測る。
    test = kept >= KEPT["50"]
    margin = lambda v: 1.96 * np.sqrt((np.bincount(drafts[test], v) ** 2).sum())
    rows, before = [], None
    for name, *stage in (("カードの点数だけ", size), ("+ 色の出やすさ", size + 1), ("+ 土地の枚数", size + 2),
                         ("+ シナジー", width - 1), ("+ 色の組", width - 1, True)):
        guess = np.zeros(len(games))
        for k in range(10):
            guess[fold == k] = score(*solve(*stage, without=k))[deck[fold == k]]
        guess -= guess[test].mean()
        g, r = (kept * guess)[test], result[test]
        slope = (g @ r) / (g @ g)
        gain = (r ** 2 - (r - slope * g) ** 2) / (kept[test] ** 2).mean() * 1e4
        more = "-" if before is None else \
            f"{(gain - before).mean():+.1f} ±{margin(gain - before - (gain - before).mean()) / len(g):.1f}"
        top, low = (r[q].mean() * 100 for q in (guess[test] >= np.quantile(guess[test], .9),
                                               guess[test] <= np.quantile(guess[test], .1)))
        rows.append((name, f"{gain.mean():.1f}", more, f"{max(gain.mean(), 0) ** .5:.2f}", f"{slope:.2f}",
                     f"{top:+.1f}", f"{low:+.1f}"))
        before = gain
    print(table(("使う要素", "説明できた分散", "1つ前との差", "標準偏差", "傾き", "上位10%", "下位10%"), rows))

    # 全要素を使った予測（上の繰り返しの最後）を10段階に分け、実際の勝率と比べる。
    average = np.mean([g["y"] for g in games])
    guess *= slope
    edges = np.quantile(guess[test], np.linspace(0, 1, 11))
    group = np.clip(np.searchsorted(edges, guess[test], side="right") - 1, 0, 9)
    rows = []
    for k in range(10):
        m = group == k
        actual = r[m].sum() / kept[test][m].sum()
        error = margin(np.where(m, r - actual * kept[test], 0)) / kept[test][m].sum()
        rows.append((f"{k + 1}", f"{m.sum():,}", f"{(average + guess[test][m].mean()) * 100:.1f}%",
                     f"{(average + actual) * 100:.1f}% ±{error * 100:.1f}"))
    print(table(("予測の順位", "試合数", "予測", "実際"), rows))

    common, extra = (v * slope * 100 for v in solve(width - 1, True))
    points, change = common[:size] * draw / 40, extra[:, :size] * draw / 40
    number = lambda v: round(float(v), 3)
    item = lambda p, m: {"points": number(p), "mean": number(m)}
    model = {"average": number(average * 100), "deck_mean": number(40 * usual @ points),
             "cards": {cards[i]["name"]: number(p) for i, p in zip(scored, points)},
             "stuck": item(common[size], center[0]), "lands": item(common[size + 1], center[1]),
             "themes": {t: item(p, m) for t, p, m in zip(THEMES, common[size + 2:], typical)}, "colors": {}}
    shift = np.average((value * extra[combo]).sum(1), weights=played)  # 全デッキの平均を0にする
    for p, colors in enumerate(COMBOS + ["他"]):
        mean = np.average(count[combo == p], axis=0, weights=played[combo == p])
        # points はその組の平均的なデッキでの差、cards は共通の点数に足すカードごとの差。
        model["colors"][colors] = item(extra[p, -1] + 40 * (mean - usual) @ change[p] - shift, 40 * mean @ change[p]) | {
            "cards": {cards[i]["name"]: number(v) for i, v in zip(scored, change[p]) if number(v)}}
    MODEL.write_text(json.dumps(model, ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")


def parse(text, names):
    """「1 カード名 (TRK) 123」形式のデッキリスト。日英どちらの名前でもよく、サイドボード以降は読まない。"""
    key = lambda name: re.sub(r"\W", "", name).casefold()
    ids = {key(name): i for i, pair in enumerate(names) for name in pair}
    deck = []
    for line in map(str.strip, text.splitlines()):
        if line.casefold() in ("sideboard", "サイドボード"):
            break
        entry = re.fullmatch(r"(\d+)[xX]?\s+(.+?)(\s+\(\w+\)(\s+\S+)?)?", line)
        if entry and key(entry[2]) not in ids:
            raise ValueError(f"カードが見つかりません: {line}")
        if entry:
            deck += [ids[key(entry[2])]] * int(entry[1])
    if len(deck) < 40:
        raise ValueError(f"デッキが{len(deck)}枚です。基本土地を含む40枚以上のリストを「1 カード名」の形式で渡してください。")
    return deck


def evaluate(ids, cards, model):
    """要素ごとの点数（ポイント）と、カード1枚ごとの点数。要素の合計を平均勝率に足すと推定勝率になる。"""
    kinds = {i: traits(cards[i]) for i in set(ids)}
    colors = main_colors(ids, kinds)
    own = model["colors"].get(colors) or model["colors"]["他"]  # 3色以上のデッキは共通の点数だけを使う
    names = {i: cards[i]["name"] for i in kinds}
    points = {i: model["cards"][n] + own["cards"].get(n, 0) for i, n in names.items() if n in model["cards"]}
    total = sum(points.get(i, 0) for i in ids) * 40 / len(ids)
    out = [("カードの点数", total - model["deck_mean"] - own["mean"], ""), ("色の組", own["points"], ja(colors))]
    stuck, lands, *themes = features(ids, kinds)
    for key, name, value, unit in (("stuck", "色の出やすさ", stuck, "色マナがそろわず出せない見込み"),
                                   ("lands", "土地の枚数", lands, "40枚換算")):
        m = model[key]
        out.append((name, m["points"] * (value - m["mean"]), f"{unit} {value:.1f}枚（平均 {m['mean']:.1f}枚）"))
    for k, (name, (_, _, unit)) in enumerate(THEMES.items()):
        m, (payoff, member) = model["themes"][name], themes[2 * k:2 * k + 2]
        if payoff:
            out.append((name, m["points"] * payoff * (member - m["mean"]),
                        f"見返り {payoff}枚・素材 {member}{unit}（見返りを使うデッキの平均 {m['mean']:.1f}{unit}）"))
    return out, points


def report(ids, cards, names, model):
    parts, points = evaluate(ids, cards, model)
    lines = [f"推定勝率 {model['average'] + sum(p for _, p, _ in parts):.1f}%"
             f"（平均 {model['average']:.1f}%。17Lands利用者の平均的な腕前で、先後が半々の場合）\n"]
    lines += [f"{round(p, 1) + 0:+6.1f}  {name}{'  ' + note if note else ''}" for name, p, note in parts]
    lines.append("\nカードの点数（1枚あたり。2色までのデッキではその色での評価）")
    count = Counter(ids)
    return "\n".join(lines + [f"{points[i]:+6.2f}  {count[i]} {names[i][1]}"
                              for i in sorted(points, key=points.get, reverse=True)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck", nargs="?", help="デッキリストのファイル。省略すると標準入力から読む")
    parser.add_argument("--fit", action="store_true", help="点数を推定し直す")
    args = parser.parse_args()
    if args.fit:
        fit()
    else:
        cards = json.loads((DATA / "cards.json").read_text(encoding="utf8"))
        japanese = json.loads((DATA / "cards_ja.json").read_text(encoding="utf8"))
        names = [(c["name"], j["name"]) for c, j in zip(cards, japanese)]
        text = Path(args.deck).read_text(encoding="utf-8-sig") if args.deck else sys.stdin.read()
        try:
            print(report(parse(text, names), cards, names, json.loads(MODEL.read_text(encoding="utf8"))))
        except ValueError as error:
            sys.exit(str(error))
