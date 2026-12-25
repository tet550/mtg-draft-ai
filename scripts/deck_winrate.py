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

from deck_stats import DATA, load, table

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
SHRINK = 400  # カードの点数を0へ寄せる強さ。試合数の少ないカードほど強く効く。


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


def features(ids, cards):
    """マナ総量のターンに色マナが足りず出せない見込みの枚数、40枚換算の土地の枚数、テーマごとの見返りと素材の枚数。"""
    size, count = len(ids), Counter(ids)
    lands = [(set(cards[i]["sources"]), n) for i, n in count.items() if cards[i]["land"]]
    stuck = 0
    for i, n in count.items():
        castable = 1
        for colors, need in cards[i]["needs"].items():
            sources = sum(m for s, m in lands if s & set(colors))
            castable *= 1 - short(size, sources, min(size, 7 + cards[i]["turn"]), need)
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
    drawn = [list(map(int, (g["hand"] + " " + g["drawn"]).split())) for g in games]
    total = np.array(list(map(len, drawn)))
    seen = np.zeros((len(games), len(cards)), np.float32)
    np.add.at(seen, (np.repeat(np.arange(len(games)), total), np.concatenate(drawn)), 1)
    count = np.array([np.bincount(d["ids"], minlength=len(cards)) / len(d["ids"]) for d in decks])[:, scored]
    raw = np.array([features(d["ids"], kinds) for d in decks])
    played = np.bincount(deck)
    payoff, member = raw[:, 2::2], raw[:, 3::2]
    typical = (played @ (payoff * member)) / (played @ payoff)  # 見返りを採用したデッキの、素材の平均枚数
    center = np.average(raw[:, :2], axis=0, weights=played)
    whole = np.column_stack([raw[:, :2] - center, payoff * (member - typical)])
    x = np.column_stack([seen[:, scored], whole[deck].astype(np.float32)]) * kept[:, None]

    # 見た枚数・そのうちの土地・先後が同じ試合どうしで比べ、引きの偏りや試合の長さの影響を除く。
    land_seen = seen[:, [k["land"] for k in kinds]].sum(1).astype(int)
    cells = [np.clip(total, 9, 26), np.minimum(land_seen, 12), [int(g["on_play"]) for g in games]]
    cell = np.unique(np.stack(cells), axis=1, return_inverse=True)[1].ravel()
    order = np.argsort(cell, kind="stable")
    starts = np.flatnonzero(np.r_[True, np.diff(cell[order]) > 0])
    weight = np.maximum(np.bincount(cell, kept ** 2), 1e-9)
    means = np.add.reduceat(x[order] * kept[order, None], starts) / weight[:, None].astype(np.float32)
    x -= means[cell] * kept[:, None]
    y = result - kept * (np.bincount(cell, kept * result) / weight)[cell]

    parts = [(x[fold == k].astype(float), y[fold == k]) for k in range(10)]
    gram, cross = [a.T @ a for a, _ in parts], [a.T @ b for a, b in parts]
    draw = total.mean()

    def solve(columns, without=None):
        use = [k for k in range(10) if k != without]
        a, b = sum(gram[k] for k in use), sum(cross[k] for k in use)
        penalty = np.r_[np.full(len(scored), SHRINK), np.ones(whole.shape[1])]
        out = np.zeros(len(penalty))
        out[:columns] = np.linalg.solve((a + np.diag(penalty))[:columns, :columns], b[:columns])
        return out

    def score(solution):
        return draw * count @ solution[:len(scored)] + whole @ solution[len(scored):]

    # 推定に使っていないドラフトでの当たり具合。区分の偏りが小さい50試合以上のプレイヤーで測る。
    test = kept >= KEPT["50"]
    margin = lambda v: 1.96 * np.sqrt((np.bincount(drafts[test], v) ** 2).sum())
    rows, before = [], None
    for name, extra in (("カードの点数だけ", 0), ("+ 色の出やすさ", 1), ("+ 土地の枚数", 2), ("+ シナジー", whole.shape[1])):
        guess = np.zeros(len(games))
        for k in range(10):
            guess[fold == k] = score(solve(len(scored) + extra, k))[deck[fold == k]]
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

    final = solve(x.shape[1]) * slope * 100
    points = final[:len(scored)] * draw / 40
    number = lambda v: round(float(v), 3)
    item = lambda p, m: {"points": number(p), "mean": number(m)}
    model = {"average": number(average * 100), "deck_mean": number(np.average(40 * count @ points, weights=played)),
             "cards": {cards[i]["name"]: number(p) for i, p in zip(scored, points)},
             "stuck": item(final[len(scored)], center[0]), "lands": item(final[len(scored) + 1], center[1]),
             "themes": {t: item(p, m) for t, p, m in zip(THEMES, final[len(scored) + 2:], typical)}}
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
    """要素ごとの点数（ポイント）。合計を平均勝率に足すと推定勝率になる。"""
    stuck, lands, *themes = features(ids, [traits(c) for c in cards])
    total = sum(model["cards"].get(cards[i]["name"], 0) for i in ids) * 40 / len(ids)
    out = [("カードの点数", total - model["deck_mean"], "")]
    for key, name, value, unit in (("stuck", "色の出やすさ", stuck, "色が足りず出せない見込み"),
                                   ("lands", "土地の枚数", lands, "40枚換算")):
        m = model[key]
        out.append((name, m["points"] * (value - m["mean"]), f"{unit} {value:.1f}枚（平均 {m['mean']:.1f}枚）"))
    for k, (name, (_, _, unit)) in enumerate(THEMES.items()):
        m, (payoff, member) = model["themes"][name], themes[2 * k:2 * k + 2]
        if payoff:
            out.append((name, m["points"] * payoff * (member - m["mean"]),
                        f"見返り {payoff}枚・素材 {member}{unit}（見返りを使うデッキの平均 {m['mean']:.1f}{unit}）"))
    return out


def report(ids, cards, names, model):
    parts = evaluate(ids, cards, model)
    lines = [f"推定勝率 {model['average'] + sum(p for _, p, _ in parts):.1f}%"
             f"（平均 {model['average']:.1f}%。17Lands利用者の平均的な腕前で、先後が半々の場合）\n"]
    lines += [f"{round(p, 1) + 0:+6.1f}  {name}{'  ' + note if note else ''}" for name, p, note in parts]
    lines.append("\nカードの点数（1枚あたり）")
    scored = [(model["cards"][cards[i]["name"]], n, names[i][1]) for i, n in Counter(ids).items()
              if cards[i]["name"] in model["cards"]]
    return "\n".join(lines + [f"{p:+6.2f}  {n} {name}" for p, n, name in sorted(scored, reverse=True)])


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
