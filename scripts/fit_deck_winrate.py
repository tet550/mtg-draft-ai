"""デッキ評価関数の点数をドラフトとシールドの試合データから推定し直し、data/trk/deck_model.json に出力する（NumPyが必要）。

推定に使っていないドラフトとシールドでの当たり具合も、それぞれ表示する。
"""
import csv
from collections import defaultdict
import gzip
import json
import random
import zlib

import numpy as np

from deck_winrate import DATA, MODEL, THEMES, features, land_terms, main_colors, traits
from land_draws import land_points, states

# 形式ごとの、取ったカード（シールドは開けたプール）とその列、デッキ、試合のファイル
FORMATS = {"ドラフト": ("drafts", "picks", "decks", "games"), "シールド": ("sealed", "pool", "sealed_decks", "sealed_games")}
# プレイヤーの勝率区分にはそのドラフト自身の結果も含まれるため、試合数の少ない人ほどデッキの差が薄まる。
# 試合数の区分ごとの、薄まらずに残る割合（1 - 1ドラフトの試合数 / 区分の平均試合数）。
KEPT = {"1": 0, "5": .22, "10": .72, "50": .88, "100": .96, "500": 1, "1000": 1}
# カードの点数を、採用率から見込まれる点数へ寄せる強さ。試合数の少ないカードほど強く効く。
# 1試合の勝敗の分散 ÷ 見込みのまわりの本当のばらつき（ドラフトを半分に分けて別々に推定した点数の共分散）から決めた。
SHRINK = {"common": 3700, "uncommon": 1200, "rare": 420, "mythic": 420}
PAIRS = ["WU", "UB", "BR", "RG", "WG", "WB", "UR", "BG", "WR", "UG"]
COMBOS = PAIRS + list("WUBRG")  # 色ごとの補正をする組: 2色10組と単色。3色以上は、補正しても予測が改善しない
CARD_SHRINK, COMBO_SHRINK = 6000, 1000  # 色の組ごとの、カードの点数のずれと、組全体の差を0へ寄せる強さ
HEAVY_SHRINK = 10000  # 重いカード1枚あたりの、色ごとの差を0へ寄せる強さ
LAND = slice(3, 6)  # デッキ全体の要素のうち、土地の枚数の項（land_terms）の位置


def read(name):
    with gzip.open(DATA / f"{name}.csv.gz", "rt", encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def load(names=FORMATS):
    """形式 names の試合と、試合のあるデッキのカードID、そのデッキの元になったプールのカードID。

    expected は、イベント・プレイヤー区分・先後が同じ試合の平均勝率。format は形式の番号（names の順）。
    """
    games, decks, pools, strata = [], [], [], defaultdict(list)
    for k, (drafts, column, lists, rounds) in enumerate(FORMATS[name] for name in names):
        drafts = {d["draft_id"]: d for d in read(drafts)}
        lists = {(d["draft_id"], d["build_index"]): d["cards"] for d in read(lists)}
        number = {}
        for g in read(rounds):
            player = drafts[g["draft_id"]]
            g["y"], g["format"] = int(g["won"]), k
            g["player"] = player["event_type"], player["player_games"], player["player_win_rate"], g["on_play"]
            g["deck"] = number.setdefault((g["draft_id"], g["build_index"]), len(decks) + len(number))
            strata[g["player"]].append(g["y"])
            games.append(g)
        ids = lambda text: list(map(int, text.split()))
        decks += [ids(lists[key]) for key in number]
        pools += [ids(drafts[draft][column]) for draft, _ in number]
    average = {player: sum(won) / len(won) for player, won in strata.items()}
    for g in games:
        g["expected"] = average[g["player"]]
    return games, decks, pools


def table(header, rows):
    lines = ["| " + " | ".join(header) + " |", "|---|" + "---:|" * (len(header) - 1)]
    return "\n".join(lines + ["| " + " | ".join(map(str, row)) + " |" for row in rows]) + "\n"


def fit():
    cards = json.loads((DATA / "cards.json").read_text(encoding="utf8"))
    games, decks, pools = load()
    kinds = [traits(c) for c in cards]
    deck = np.array([g["deck"] for g in games])
    result = np.array([g["y"] - g["expected"] for g in games])
    drafts = np.unique([g["draft_id"] for g in games], return_inverse=True)[1]
    fold = np.array([zlib.crc32(g["draft_id"].encode()) % 10 for g in games])
    kept = np.array([KEPT[g["player"][1]] for g in games], np.float32)
    form = np.array([g["format"] for g in games])

    # 採用率: 取った枚数（シールドはプールの枚数）のうち、メインデッキに入った割合
    picked, adopted = (np.bincount(np.concatenate(x), minlength=len(cards)) for x in (pools, decks))

    # 土地1枚と呪文1枚を入れ替えたデッキ（試合はない）を加える。土地の枚数につられて、ほかの要素が変わる量を調べるのに使う。
    land, rng = [k["land"] for k in kinds], random.Random(0)
    before_swap = rng.sample(range(len(decks)), 10000)
    for k, i in enumerate(before_swap):
        take, add = ([c for c in decks[i] if land[c] == (k % 2 == side)] for side in (0, 1))
        decks.append(decks[i] + [rng.choice(add)])
        decks[-1].remove(rng.choice(take))

    # カードは「引いた枚数」、デッキ全体の要素は「デッキの値」を説明に使う。基本土地には点数を付けない。
    scored = [i for i, c in enumerate(cards) if "Basic" not in c["type_line"]]
    size = len(scored)
    drawn = [list(map(int, (g["hand"] + " " + g["drawn"]).split())) for g in games]
    total = np.array(list(map(len, drawn)))
    seen = np.zeros((len(games), len(cards)), np.float32)
    np.add.at(seen, (np.repeat(np.arange(len(games)), total), np.concatenate(drawn)), 1)
    count = np.array([np.bincount(ids, minlength=len(cards)) / len(ids) for ids in decks])[:, scored]
    raw = np.array([features(ids, kinds) for ids in decks])
    # 引きの違いから求めた土地の価値（land_terms の係数）。行ごとに分割を1つずつ除き、最後の行は全試合を使う。
    land_worth = land_points(states(games, decks, land), raw[deck, 3], np.array([fold != k for k in range(11)], float)) / 100
    main = [main_colors(ids, kinds) for ids in decks]
    combo = np.array([(COMBOS + [colors]).index(colors) for colors in main])  # 組の番号。補正をしないデッキは最後の番号
    # 組ごとの補正の出発点。単色は試合が少ないため、その色を含む2色4組の平均から始める。
    start = np.eye(len(COMBOS) + 1, len(COMBOS))
    for p, color in enumerate("WUBRG", len(PAIRS)):
        start[p, :len(PAIRS)] = [(color in pair) / 4 for pair in PAIRS]
    # 平均的なデッキは、ドラフトの試合の平均とする。推定勝率の基準になる。
    played = np.bincount(deck, form == 0, len(decks))
    payoff, member = raw[:, 5::2], raw[:, 6::2]
    typical = (played @ (payoff * member)) / (played @ payoff)  # 見返りを採用したデッキの、素材の平均枚数
    center, third = np.average(raw[:, :2], axis=0, weights=played)
    heavy = np.array([np.average(raw[combo == p, 4], weights=played[combo == p]) for p in range(len(start))])
    share = np.array([[(c in colors) / max(1, len(colors)) for c in "WUBRG"] for colors in main])
    # デッキ全体の要素: 全体の平均、色の出やすさ、3色以上か、土地、シナジー、色の組、色ごとの重いカード
    whole = np.column_stack([np.ones(len(decks)), raw[:, :2] - [center, third], *land_terms(raw[:, 2], raw[:, 3]),
                             payoff * (member - typical), start[combo], share * (raw[:, 4] - heavy[combo])[:, None]])
    shared = LAND.stop + len(THEMES)  # 色によらない要素の数。カードの点数を求めるときも、これらの影響を除く
    whole_penalty = np.r_[0, np.ones(shared - 1), np.full(len(COMBOS), COMBO_SHRINK), np.full(5, HEAVY_SHRINK)]
    in_sealed = np.bincount(deck, form, len(decks)) > 0  # 形式による平均の差は、デッキ全体の要素とは別に除く

    # 土地1枚と呪文1枚の入れ替えで変わる量を land_terms の係数に直す行列と、デッキ全体の要素それぞれの係数
    swapped = slice(-len(before_swap), None)
    moved = whole[swapped] - whole[before_swap]
    per_land = np.linalg.pinv(moved[:, LAND])
    follow = per_land @ moved
    follow[:, LAND] = 0
    # カード1枚ごとの、色マナがそろわず出せない見込みを変える量（2色土地なら減り、色拘束の強い呪文なら増える）
    change = np.column_stack([moved[:, LAND], 40 * (count[swapped] - count[before_swap])])
    ease = np.linalg.solve(change.T @ change + np.eye(change.shape[1]), change.T @ moved[:, 1])[-size:]

    x = np.column_stack([seen[:, scored], whole[deck, 1:shared].astype(np.float32)])
    # 色の出やすさには、その試合で引いたカードの分も反映する。カードの点数と重ねて数えないようにするため。
    x[:, size] += (seen[:, scored] @ ease - total * (count @ ease)[deck]) * 40 / total.mean()
    x *= kept[:, None]

    # 形式・見た枚数・そのうちの土地・先後が同じ試合どうしで比べ、引きの偏りや試合の長さの影響を除く。
    land_seen = seen[:, land].sum(1).astype(int)
    cells = [np.clip(total, 9, 26), np.minimum(land_seen, 12), [int(g["on_play"]) for g in games], form]
    cell = np.unique(np.stack(cells), axis=1, return_inverse=True)[1].ravel()
    order = np.argsort(cell, kind="stable")
    starts = np.flatnonzero(np.r_[True, np.diff(cell[order]) > 0])
    weight = np.maximum(np.bincount(cell, kept ** 2), 1e-9)
    means = np.add.reduceat(x[order] * kept[order, None], starts) / weight[:, None].astype(np.float32)
    x -= means[cell] * kept[:, None]
    y = result - kept * (np.bincount(cell, kept * result) / weight)[cell]

    width = x.shape[1]
    gram, cross = np.zeros((10, len(COMBOS) + 1, width, width)), np.zeros((10, len(COMBOS) + 1, width))
    for k, p in np.ndindex(cross.shape[:2]):
        m = (fold == k) & (combo[deck] == p)
        part = x[m].astype(float)
        gram[k, p], cross[k, p] = part.T @ part, part.T @ y[m]
    draw = total.mean()
    usual = np.average(count, axis=0, weights=played)
    # カードの点数は、採用率に比例する分は寄せずに、そこからのずれだけを0へ寄せる。土地は採用率を使わない。
    penalty = np.r_[[SHRINK[cards[i]["rarity"]] for i in scored], whole_penalty[1:shared]]
    spell = ~np.array(land)[scored]
    rate = (adopted / np.maximum(picked, 1))[scored]
    rate = np.r_[(rate - np.average(rate, weights=usual * spell)) * spell, np.zeros(shared - 1)]
    prior = np.diag(penalty) - np.outer(penalty * rate, penalty * rate) / (penalty @ rate ** 2)
    value = draw * (count - usual)
    weight, won = (np.bincount(deck, v, len(decks)) for v in (kept ** 2, kept * result))
    deck_fold = np.zeros(len(decks), int)
    deck_fold[deck] = fold

    def solve(used, by_combo=False, without=None):
        """カードの点数、その色の組ごとの差、デッキ全体の要素（先頭から used 個）の点数と、全デッキの予測。"""
        use = [k for k in range(10) if k != without]
        a, b = gram[use].sum(0), cross[use].sum(0)
        # 1段階目: 引きの違いからカードの点数を求める。組ごとの差は、共通の点数で説明しきれずに残った分を0へ強く寄せる。
        n = size + min(used, shared) - 1
        points = np.linalg.solve(a.sum(0)[:n, :n] + prior[:n, :n], b.sum(0)[:n])
        change = np.zeros((len(start), size))
        for p in range(len(COMBOS) if by_combo else 0):
            change[p] = start[p, :p] @ change[:p]
            rest = b[p, :size] - a[p, :size, :n] @ points - a[p, :size, :size] @ change[p]
            change[p] += np.linalg.solve(a[p, :size, :size] + CARD_SHRINK * np.eye(size), rest)
        # 2段階目: カードの点数で説明しきれないデッキの勝率の差から、デッキ全体の要素の点数を求める。
        guess = value @ points[:size] + (value * change[combo]).sum(1)
        x = np.column_stack([whole[:, :used], in_sealed])
        if used >= LAND.stop:
            # 土地の枚数だけは、呪文と入れ替えたときの差の合計が、引きの違いから求めた土地の価値と合うように決める。
            worth = land_worth[-1 if without is None else without] - per_land @ (guess[swapped] - guess[before_swap])
            guess += whole[:, LAND] @ worth
            x[:, :used] -= whole[:, LAND] @ follow[:, :used]
            x[:, LAND] = 0
        m = deck_fold != without
        shrink = np.diag(np.r_[whole_penalty[:used], 0])
        part = np.linalg.solve((x[m].T * weight[m]) @ x[m] + shrink, x[m].T @ (won - weight * guess)[m])
        guess += x @ part
        part = part[:used]
        if used >= LAND.stop:
            part[LAND] = worth - follow[:, :used] @ part
        return points[:size], change, part, guess

    # 推定に使っていないドラフトとシールドでの当たり具合。区分の偏りが小さい50試合以上のプレイヤーで測る。
    tests = [(kept >= KEPT["50"]) & (form == k) for k in range(len(FORMATS))]
    guesses = {}
    for name, *stage in (("カードの点数だけ", 1), ("+ 色の出やすさ", LAND.start), ("+ 土地の枚数", LAND.stop), ("+ シナジー", shared),
                         ("+ 色の組", shared + len(COMBOS), True), ("+ マナカーブ", whole.shape[1], True)):
        guess = guesses[name] = np.zeros(len(games))
        for k in range(10):
            guess[fold == k] = solve(*stage, without=k)[-1][deck[fold == k]]
        for test in tests:
            guess[test] -= guess[test].mean()
    # 全要素を使った予測（上の繰り返しの最後）が、実際の差と同じ大きさになる倍率
    fit = lambda test: ((kept * guess)[test] @ result[test]) / ((kept * guess)[test] @ (kept * guess)[test])
    slope = fit(tests[0] | tests[1])
    average = [np.mean([g["y"] for g in games if g["format"] == k]) for k in range(len(FORMATS))]
    for name, test, mean in zip(FORMATS, tests, average):
        margin = lambda v: 1.96 * np.sqrt((np.bincount(drafts[test], v) ** 2).sum())
        rows, before, r = [], None, result[test]
        for stage, guess in guesses.items():
            g, own = (kept * guess)[test], fit(test)
            gain = (r ** 2 - (r - own * g) ** 2) / (kept[test] ** 2).mean() * 1e4
            more = "-" if before is None else \
                f"{(gain - before).mean():+.1f} ±{margin(gain - before - (gain - before).mean()) / len(g):.1f}"
            top, low = (r[q].mean() * 100 for q in (guess[test] >= np.quantile(guess[test], .9),
                                                   guess[test] <= np.quantile(guess[test], .1)))
            rows.append((stage, f"{gain.mean():.1f}", more, f"{max(gain.mean(), 0) ** .5:.2f}", f"{own:.2f}",
                         f"{top:+.1f}", f"{low:+.1f}"))
            before = gain
        print(f"{name}（{test.sum():,}試合）\n")
        print(table(("使う要素", "説明できた分散", "1つ前との差", "標準偏差", "傾き", "上位10%", "下位10%"), rows))

        # 全要素を使った予測を10段階に分け、実際の勝率と比べる。
        guess = guess * slope
        edges = np.quantile(guess[test], np.linspace(0, 1, 11))
        group = np.clip(np.searchsorted(edges, guess[test], side="right") - 1, 0, 9)
        rows = []
        for k in range(10):
            m = group == k
            actual = r[m].sum() / kept[test][m].sum()
            error = margin(np.where(m, r - actual * kept[test], 0)) / kept[test][m].sum()
            rows.append((f"{k + 1}", f"{m.sum():,}", f"{(mean + guess[test][m].mean()) * 100:.1f}%",
                         f"{(mean + actual) * 100:.1f}% ±{error * 100:.1f}"))
        print(table(("予測の順位", "試合数", "予測", "実際"), rows))

    points, change, part, _ = (v * slope * 100 for v in solve(whole.shape[1], True))
    shift = np.average((value * change[combo]).sum(1) + whole[:, shared:] @ part[shared:], weights=played)
    points, change = points * draw / 40, change * draw / 40
    offset = start @ part[shared:shared + len(COMBOS)] - shift  # 組全体の差。全デッキの平均を0にする
    number = lambda v: round(float(v), 3)
    item = lambda p, m: {"points": number(p), "mean": number(m)}
    # 土地が増えて色も出やすくなる分は、土地の枚数の点数に含める。色の出やすさは、土地の枚数と重さが同じデッキの平均と比べる。
    # どちらも、17枚のときの値と land_terms の係数で表す。
    by_land = lambda p, mean: list(map(number, [mean - np.average(whole[:, LAND] @ p, weights=played), *p]))
    model = {"average": number(average[0] * 100), "deck_mean": number(40 * usual @ points),
             "cards": {cards[i]["name"]: number(p) for i, p in zip(scored, points)},
             "stuck": {"points": number(part[1]), "usual": by_land(follow[:, 1], center)}, "third": item(part[2], third),
             "lands": by_land(part[LAND] + part[1] * follow[:, 1], 0),
             "heavy": {color: number(p) for color, p in zip("WUBRG", part[-5:])},
             "themes": {t: item(p, m) for t, p, m in zip(THEMES, part[LAND.stop:], typical)}, "colors": {}}
    for p, colors in enumerate(COMBOS + ["他"]):
        mean = np.average(count[combo == p], axis=0, weights=played[combo == p])
        # points はその組の平均的なデッキでの差、cards は共通の点数に足すカードごとの差。
        model["colors"][colors] = item(offset[p] + 40 * (mean - usual) @ change[p], 40 * mean @ change[p]) | {
            "heavy": number(heavy[p]), "cards": {cards[i]["name"]: number(v) for i, v in zip(scored, change[p]) if number(v)}}
    MODEL.write_text(json.dumps(model, ensure_ascii=False, indent=1) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    fit()
