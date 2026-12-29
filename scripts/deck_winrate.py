"""デッキ評価関数: 完成したデッキのリストから勝率を推定する。使い方は docs/deck_winrate.md を参照。"""
import argparse
from collections import Counter
from functools import lru_cache
import json
from math import comb
from pathlib import Path
import re
import sys

DATA = Path(__file__).resolve().parents[1] / "data/trk"
MODEL = DATA / "deck_model.json"  # 点数。fit_deck_winrate.py で推定する
COLORS = {"W": "白", "U": "青", "B": "黒", "R": "赤", "G": "緑"}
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
LATE = 5  # 色マナがそろうのを、マナ総量のターンの何ターン後まで待つか
HEAVY = 5  # マナカーブは、マナ総量がこれ以上のカードの枚数で測る


def traits(card):
    """カードの性質: 土地か、出せる色、起動型能力のコストの色、必要な色マナ、テーマの見返り・素材か。"""
    return read_card(card["type_line"], card["oracle_text"], card["mana_cost"], card["cmc"])


@lru_cache(None)
def read_card(kind, oracle, cost, cmc):
    text = re.sub(r"\([^)]*\)", "", oracle)
    # 生み出すトークンの能力（引用符の中）は、その土地自身が出せる色に数えない。
    mana = re.sub(r'"[^"]*"', "", oracle)
    if "Add one mana of any color" in mana or "earch your library for a basic land" in mana:
        sources = "WUBRG"
    else:
        sources = "".join(re.findall("[WUBRG]", "".join(re.findall(r"\{T\}: Add ([^.]*)\.", mana))))
    # 起動型能力のコスト（各行の最初の「:」より前）の記号にある色。トークンの能力（引用符の中）は除く。
    costs = [line.split(":", 1)[0] for line in re.sub(r'"[^"]*"', "", text).split("\n") if ":" in line]
    uses = "".join(c for c in "WUBRG" if any(c in s for cost in costs for s in re.findall(r"\{[^}]+\}", cost)))
    symbols = ("".join(re.findall("[WUBRG]", s)) for s in re.findall(r"\{[^}]+\}", cost))
    return {"land": "Land" in kind, "sources": sources, "uses": uses, "needs": Counter(filter(None, symbols)),
            "turn": max(1, int(cmc)),
            "payoff": [bool(re.search(p, text)) for p, _, _ in THEMES.values()],
            "member": [bool(m(kind, text)) for _, m, _ in THEMES.values()]}


@lru_cache(None)
def short(size, sources, draws, need):
    """draws枚引いて、sources枚ある色源が need枚に届かない確率。"""
    return sum(comb(sources, k) * comb(size - sources, draws - k) for k in range(need)) / comb(size, draws)


def main_colors(ids, cards, least=4):
    """主な色: その色のマナ（混成を除く）を必要とするカードが least 枚以上ある色。4枚なら17Landsの区分と99.6%一致する。"""
    count = Counter(color for i in ids for color in cards[i]["needs"] if len(color) == 1)
    return "".join(c for c in "WUBRG" if count[c] >= least)


def land_terms(lands, average):
    """土地の枚数の影響を表す式の項: 17枚との差、その2乗、差 × 土地以外の平均マナ総量（3.0との差）。"""
    more = lands - 17
    return more, more ** 2, more * (average - 3)


def features(ids, cards):
    """デッキの特徴。枚数は40枚換算。

    色マナが遅れてもそろわず出せない見込みの枚数、3色以上の色が要るか（タッチを含む）、土地の枚数、
    土地以外の平均マナ総量、重いカードの枚数、テーマごとの見返りと素材の枚数。
    """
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
    turns = [cards[i]["turn"] for i in ids if not cards[i]["land"]]
    average = sum(turns) / max(1, len(turns))
    # 範囲の外は試合が少ないため、土地は13枚・20枚、重いカードは1枚・8枚と同じ扱いにする。
    return [stuck, len(main_colors(ids, cards, 1)) >= 3, min(20, max(13, (size - len(turns)) * 40 / size)), average,
            min(8, max(1, sum(turn >= HEAVY for turn in turns) * 40 / size)), *themes]


def load_model():
    """parse と evaluate に渡す、カード情報（ID順）、カードの英語名と日本語名、点数。"""
    cards, japanese, model = (json.loads(path.read_text(encoding="utf8"))
                              for path in (DATA / "cards.json", DATA / "cards_ja.json", MODEL))
    return cards, [(c["name"], j["name"]) for c, j in zip(cards, japanese)], model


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
    """推定勝率（%）、要素ごとの点数と説明、カード1枚あたりの点数を返す。要素の点数の合計を平均勝率に足すと推定勝率になる。"""
    kinds = {i: traits(cards[i]) for i in set(ids)}
    colors = main_colors(ids, kinds)
    own = model["colors"].get(colors) or model["colors"]["他"]  # 3色以上のデッキは共通の点数だけを使う
    names = {i: cards[i]["name"] for i in kinds}
    points = {i: model["cards"][n] + own["cards"].get(n, 0) for i, n in names.items() if n in model["cards"]}
    total = sum(points.get(i, 0) for i in ids) * 40 / len(ids)
    out = [("カードの点数", total - model["deck_mean"] - own["mean"], ""),
           ("色の組", own["points"], "".join(COLORS[c] for c in colors))]
    stuck, third, lands, average, heavy, *themes = features(ids, kinds)
    by_land = lambda p, lands: p[0] + sum(a * b for a, b in zip(p[1:], land_terms(lands, average)))
    usual = by_land(model["stuck"]["usual"], lands)  # 土地の枚数と平均マナ総量が同じデッキの平均
    out.append(("色の出やすさ", model["stuck"]["points"] * (stuck - usual)
                + model["third"]["points"] * (third - model["third"]["mean"]),
                f"色マナがそろわず出せない見込み {stuck:.1f}枚（土地の枚数と重さが同じデッキの平均 {usual:.1f}枚）"
                f"{'・3色以上' if third else ''}"))
    worth = by_land(model["lands"], lands)
    out.append(("土地の枚数", worth, f"40枚換算 {lands:.1f}枚・土地以外の平均マナ総量 {average:.1f}"
                f"（最後の1枚の価値 {worth - by_land(model['lands'], lands - 1):+.1f}点）"))
    slope = sum(model["heavy"][c] for c in colors) / max(1, len(colors))  # 主な色の平均
    edge, same = {1: "以下", 8: "以上"}.get(heavy, ""), "同じ色" if colors in model["colors"] else "3色以上"
    out.append(("マナカーブ", slope * (heavy - own["heavy"]),
                f"{HEAVY}マナ以上 {heavy:.1f}枚{edge}（{same}のデッキの平均 {own['heavy']:.1f}枚）"))
    for k, (name, (_, _, unit)) in enumerate(THEMES.items()):
        m, (payoff, member) = model["themes"][name], themes[2 * k:2 * k + 2]
        if payoff:
            out.append((name, m["points"] * payoff * (member - m["mean"]),
                        f"見返り {payoff}枚・素材 {member}{unit}（見返りを使うデッキの平均 {m['mean']:.1f}{unit}）"))
    return model["average"] + sum(p for _, p, _ in out), out, points


def report(ids, cards, names, model):
    winrate, parts, points = evaluate(ids, cards, model)
    lines = [f"推定勝率 {winrate:.1f}%"
             f"（平均 {model['average']:.1f}%。17Lands利用者の平均的な腕前で、先後が半々の場合）\n"]
    lines += [f"{round(p, 1) + 0:+6.1f}  {name}{'  ' + note if note else ''}" for name, p, note in parts]
    lines.append("\nカードの点数（1枚あたり。2色までのデッキではその色での評価）")
    count = Counter(ids)
    return "\n".join(lines + [f"{points[i]:+6.2f}  {count[i]} {names[i][1]}"
                              for i in sorted(points, key=lambda i: (-points[i], i))])  # 同じ点数はIDの順


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck", nargs="?", help="デッキリストのファイル。省略すると標準入力から読む")
    args = parser.parse_args()
    text = Path(args.deck).read_text(encoding="utf-8-sig") if args.deck else sys.stdin.read()
    cards, names, model = load_model()
    try:
        print(report(parse(text, names), cards, names, model))
    except ValueError as error:
        sys.exit(str(error))
