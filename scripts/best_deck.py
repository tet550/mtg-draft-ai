"""最高デッキ: 17Lands の実際のドラフトの卓で、席0（17Lands の利用者）が取れたカードから組める最も推定勝率の高いデッキを探す。

ピックの精度の上限の目安にする。卓で別の取り方を試す draft と、取ったカードから組む pool_deck もある。
使い方は docs/best_deck.md と docs/draft.md を参照。Python 3.11+
"""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv
import gzip
import itertools
import math
import random
import sys

from deck_winrate import COLORS, DATA, LATE, THEMES, evaluate, load_model, main_colors, report, short, traits
from fetch_trk import PACK_SIZE, PACKS as ROUNDS, SEATS

DECK = 40
FIRST = SEATS  # ラウンドごとに、初めて見るパックの数
WHEEL = PACK_SIZE - SEATS  # ラウンドの1〜6手目に見るパックは、8手後にもう一度回ってくる
COMBOS = [*"WUBRG", *(a + b for i, a in enumerate("WUBRG") for b in "WUBRG"[i + 1:])]  # 主な色: 単色5つと2色10組
LANDS = (16, 17)  # 土地の枚数
# 構成の範囲（docs/deck_winrate.md の、実際の40枚デッキの9割）。土地以外のカードで数える。
CREATURES = (11, 18)
CHEAP = (6, 14)  # マナ総量2以下
HEAVY = (1, 7)  # マナ総量5以上
AVERAGE = (2.5, 3.7)  # マナ総量の平均
# テーマの見返りの枚数と、見返りを入れたときの素材の数の上限（decks.csv.gz の40枚デッキの95%）。
# テーマの点数は見返り × 素材の積で増えるため、実際のデッキにないほど重ねると過大に出る。
THEME_LIMITS = {"アーティファクト・クリーチャー": (4, 15), "クリーチャーでない呪文": (3, 14), "クリンゴン": (1, 10),
                "ジレンマ": (2, 10), "ストレンジ・ニュー・ワールド": (4, 11)}
# 探索の設定
PENALTY = 100  # 構成の範囲から1枚外れるごとに推定勝率から引く値
MARGIN = 1.0  # 見積もりがこれより下がる変更は確かめない
TOP = 3  # 呪文の枚数が変わる変更は、訪問ごとに見積もりの上位この数だけ組にする
GAP = 1.5  # 山登りの結果が最高からこの範囲の組と、構成の範囲に入らなかった組だけ、さらに探す
KICKS = 50  # 揺さぶりの回数
STRENGTHS = (2, 3, 4)  # 揺さぶりで取り方を変える訪問の数

CARDS, NAMES, MODEL = load_model()
TRAITS = [traits(c) for c in CARDS]
CREATURE = ["Creature" in c["type_line"] for c in CARDS]
DRAWS = [min(DECK, 7 + LATE + t["turn"]) for t in TRAITS]  # 色マナがそろうのを待つ枚数（deck_winrate と同じ）
BASIC_ID = {c: next(i for i, (en, _) in enumerate(NAMES) if en == name)
            for c, name in zip("WUBRG", ("Plains", "Island", "Swamp", "Mountain", "Forest"))}
THEME = list(MODEL["themes"].values())
LIMITS = [THEME_LIMITS[name] for name in THEMES]
NAMED = [unit for _, _, unit in THEMES.values()].index("種類")  # 素材を土地の名前の種類で数えるテーマ


class Table:
    """卓: 17Lands のドラフト1回。席0は17Lands の利用者で、手番ごとのピックと見たパック（カードIDの昇順）が実測されている。

    手番は0〜41（ラウンド × 14 + ラウンド内の手番）。
    """

    def __init__(self, number, draft_id, picks, packs):
        self.number, self.draft_id, self.picks, self.packs = number, draft_id, picks, packs


def load_tables(start=0, count=None):
    """packs.csv.gz の start 番目（0から数える）からの卓。卓の番号は行の位置。"""
    with gzip.open(DATA / "packs.csv.gz", "rt", encoding="utf8", newline="") as f:
        rows = itertools.islice(csv.DictReader(f), start, None if count is None else start + count)
        for number, row in enumerate(rows, start):
            packs = [tuple(map(int, pack.split())) for pack in row["packs"].split("|")]
            yield Table(number, row["draft_id"], tuple(map(int, row["picks"].split())), packs)


def load_table(number):
    """卓 number。なければ ValueError。"""
    table = next(load_tables(number, 1), None)
    if table is None:
        raise ValueError(f"卓 {number} はありません（packs.csv.gz の行数より小さい番号を指定してください）")
    return table


def wheel(table, step, card):
    """席0が手番 step（各ラウンドの1〜6手目）に card を取ったとき、8手後に回ってくるパック。

    実測の8手後のパックから card を1枚除く。17Lands の利用者と同じカードを取ったときは実測のまま。
    利用者が取ったカードは他席の誰かが代わりに取り、他席のほかのピックは変わらないものとみなす。
    """
    rest = list(table.packs[step + SEATS])
    if card != table.picks[step] and card in rest:
        rest.remove(card)
    return rest


def draft(table, choose):
    """卓で席0が choose(手番, パック) の位置のカードを取ったときの、手番ごとのピック。

    各ラウンドの1〜8手目は実測のパック、9〜14手目は8手前に取ったカードによる wheel のパックから取る。
    パックが空の手番（6手目に、14手目に戻ってくるはずの1枚を取ったときの14手目）のピックは None。
    """
    picks = []
    for step in range(ROUNDS * PACK_SIZE):
        pack = list(table.packs[step]) if step % PACK_SIZE < FIRST else wheel(table, step - SEATS, picks[step - SEATS])
        picks.append(pack[choose(step, pack)] if pack else None)
    return picks


class Visit:
    """各ラウンドの1〜8手目に席0が初めて見るパックと、取れる（初回, 8手後）の組。"""

    def __init__(self, table, step):
        self.step, self.pack = step, table.packs[step]
        self.pairs = set()
        if step % PACK_SIZE < WHEEL:
            for a in self.pack:
                self.pairs.update((a, b) for b in wheel(table, step, a))


def visits(table):
    """席0が初めて見る24パック。"""
    return [Visit(table, r * PACK_SIZE + k) for r in range(ROUNDS) for k in range(FIRST)]


class Features(dict):
    """カードID → 特徴。色マナがそろわない見込みは、使うカードの分だけ計算する。"""

    def __init__(self, fixed, count, splits):
        super().__init__()
        self.fixed, self.count, self.splits = fixed, count, splits

    def __missing__(self, card):
        needs = TRAITS[card]["needs"].items()
        self[card] = self.fixed[card] + [
            1 - math.prod(1 - short(DECK, self.count[k][j], DRAWS[card], n) for k, n in needs) for j in range(self.splits)]
        return self[card]


class Mode:
    """主な色（1〜2色）と土地の枚数を決めたときの、使えるカードと推定勝率の計算。

    推定勝率は deck_winrate.evaluate と同じ式を、カードごとの特徴の和から計算する。
    基本土地の色の配分は、色マナが最もそろう配分を選ぶ。
    """

    def __init__(self, seen, colors, lands):
        """seen は取れるカードID。"""
        self.colors, self.lands, self.size = colors, lands, DECK - lands
        own, more = MODEL["colors"][colors], lands - 17
        stuck, worth = MODEL["stuck"], MODEL["lands"]
        self.slope = sum(MODEL["heavy"][c] for c in colors) / len(colors)
        # 平均マナ総量によらない部分の合計と、平均マナ総量が1増えるごとの値。
        self.base = (MODEL["average"] - MODEL["deck_mean"] - own["mean"] + own["points"] - self.slope * own["heavy"]
                     + worth[0] + worth[1] * more + worth[2] * more ** 2
                     - stuck["points"] * (stuck["usual"][0] + stuck["usual"][1] * more + stuck["usual"][2] * more ** 2))
        self.per_average = more * (worth[3] - stuck["points"] * stuck["usual"][3])
        self.spells = sorted(c for c in seen if not TRAITS[c]["land"] and self.castable(c))
        self.nonbasic = sorted(c for c in seen if TRAITS[c]["land"] and c not in BASIC_ID.values() and self.usable(c))
        self.keys = sorted({k for c in self.spells for k in TRAITS[c]["needs"]})
        # 特徴: 点数、ターン、重いカード、クリーチャー、2マナ以下、マナ総量、主な色ごとの必要なカード、
        # テーマごとの見返りと素材、基本土地の配分ごとの色マナがそろわない見込み。
        self.pay = 6 + len(colors)
        self.mem = self.pay + len(THEME)
        self.stk = self.mem + len(THEME)
        self.fixed = {}
        for c in self.spells + self.nonbasic:
            t, card, spell = TRAITS[c], CARDS[c], not TRAITS[c]["land"]
            name = card["name"]
            points = MODEL["cards"][name] + own["cards"].get(name, 0) if name in MODEL["cards"] else 0.0
            self.fixed[c] = [points, *(x * spell for x in (t["turn"], t["turn"] >= 5, CREATURE[c], card["cmc"] <= 2,
                                                          card["cmc"])),
                             *(spell and color in t["needs"] for color in colors), *t["payoff"], *t["member"]]
        self.cache, self.by_lands = {}, {}
        # 基本土地の枚数ごと・1色目の枚数ごとの、基本土地の名前の種類。
        self.basic_names = [[(j > 0) + (j < basics) for j in range(basics + 1)] if len(colors) == 2 else [int(basics > 0)]
                            for basics in range(lands + 1)]

    def castable(self, card):
        return all(set(key) & set(self.colors) for key in TRAITS[card]["needs"])

    def usable(self, land):
        """起動型能力のコストの色がすべて主な色で、色マナを出すなら主な色を1色以上出す土地か。

        評価関数は能力やマナに要る色を見ずに点数を足すので、デッキの色では使えない土地（主な色にない色で起動する
        異常現象の土地など）を除く。
        """
        t = TRAITS[land]
        return set(t["uses"]) <= set(self.colors) and (not t["sources"] or bool(set(t["sources"]) & set(self.colors)))

    def vectors(self, lands):
        """基本土地以外の土地の組に対する、カードごとの特徴。色源の数が同じ組は同じ値を共有する。"""
        key = tuple(sorted(lands))
        if key not in self.by_lands:
            basics = self.lands - len(lands)
            sources = [sum(bool(set(TRAITS[c]["sources"]) & set(k)) for c in lands) for k in self.keys]
            signature = (basics, *sources)
            if signature not in self.cache:
                first, second = self.colors[0], self.colors[-1]
                split = range(basics + 1) if len(self.colors) == 2 else [basics]
                count = {k: [n + (j if first in k else 0) + (basics - j if second in k and first != second else 0)
                             for j in split] for k, n in zip(self.keys, sources)}
                self.cache[signature] = Features(self.fixed, count, len(split))
            self.by_lands[key] = self.cache[signature]
        return self.by_lands[key]

    def total(self, cards):
        """デッキ（基本土地を除く）の特徴の和と、基本土地以外の土地の名前の種類と枚数。"""
        lands = [c for c in cards if TRAITS[c]["land"]]
        table = self.vectors(lands)
        return [sum(col) for col in zip(*(table[c] for c in cards))], len(set(lands)), len(lands)

    def score(self, total, names, count):
        """(推定勝率, 構成の範囲から外れた枚数, 基本土地の1色目の枚数)。"""
        kinds, coef = self.basic_names[self.lands - count], MODEL["stuck"]["points"]
        named = THEME[NAMED]["points"] * total[self.pay + NAMED]
        values = [coef * s + named * k for s, k in zip(total[self.stk:], kinds)]
        split = values.index(max(values))
        heavy, size = total[2], self.size
        win = (self.base + total[0] + self.per_average * (total[1] / size - 3) + values[split]
               + self.slope * min(8, max(1, heavy)) - named * kinds[split])
        off = (max(0, CREATURES[0] - total[3], total[3] - CREATURES[1]) + max(0, CHEAP[0] - total[4], total[4] - CHEAP[1])
               + max(0, HEAVY[0] - heavy, heavy - HEAVY[1])
               + max(0, AVERAGE[0] * size - total[5], total[5] - AVERAGE[1] * size)
               + sum(max(0, 4 - total[6 + i]) for i in range(len(self.colors))))
        for t, (theme, (payoffs, members)) in enumerate(zip(THEME, LIMITS)):
            payoff = total[self.pay + t]
            member = names + kinds[split] if t == NAMED else total[self.mem + t]
            win += theme["points"] * payoff * (member - theme["mean"])
            off += max(0, payoff - payoffs) + (payoff > 0) * max(0, member - members)
        return win, off, split

    def ids(self, cards, split):
        """deck_winrate に渡すカードIDのリスト（基本土地を含む40枚）。"""
        basics = self.lands - sum(TRAITS[c]["land"] for c in cards)
        first = split if len(self.colors) == 2 else basics
        return [*cards, *[BASIC_ID[self.colors[0]]] * first, *[BASIC_ID[self.colors[-1]]] * (basics - first)]


def choices(table):
    """訪問ごとの取り方: 取らない、初回に1枚、初回と8手後に1枚ずつ。取るカードの組で重複を除く。"""
    return [sorted({()} | {(a,) for a in v.pack} | {tuple(sorted(p)) for p in v.pairs}) for v in table]


def diff(old, new):
    """取り方を old から new に変えたときに、デッキから抜けるカードと加わるカード。"""
    added, removed = list(new), []
    for c in old:
        if c in added:
            added.remove(c)
        else:
            removed.append(c)
    return removed, added


class State:
    """訪問ごとの取り方（番号）と、そのデッキの推定勝率。"""

    def __init__(self, search, pick):
        mode = search.mode
        self.pick = list(pick)
        self.cards = [c for v, j in enumerate(pick) for c in search.options[v][j]]
        self.total, self.names, self.count = mode.total(self.cards)
        self.key, self.win, self.off, self.split = search.value(self.total, self.names, self.count)
        self.table = mode.vectors([c for c in self.cards if TRAITS[c]["land"]])


class Search:
    """主な色と土地の枚数を決めたときの探索。呪文の枚数を保ったまま、1〜3訪問の取り方を変えて推定勝率を上げる。"""

    def __init__(self, mode, options):
        self.mode = mode
        usable = set(mode.spells) | set(mode.nonbasic)
        self.options = [[o for o in opts if all(c in usable for c in o)] for opts in options]
        self.spells = [[sum(not TRAITS[c]["land"] for c in o) for o in opts] for opts in self.options]
        self.index = [{o: j for j, o in enumerate(opts)} for opts in self.options]
        self.ban = None  # 見返りを使わせないテーマ

    def value(self, total, names, count):
        """(探索用の値, 推定勝率, 範囲外の枚数, 基本土地の1色目の枚数)。探索用の値は推定勝率から範囲外の罰則を引いたもの。"""
        if count > self.mode.lands:
            return -math.inf, -math.inf, math.inf, 0
        win, off, split = self.mode.score(total, names, count)
        if self.ban is not None:
            off += total[self.mode.pay + self.ban]
        return win - PENALTY * off, win, off, split

    def evaluate(self, state, changes):
        """取り方を変えたときの探索用の値（推定勝率 − 範囲外の罰則）。"""
        removed, added = [], []
        for v, i, j in changes:
            r, a = diff(self.options[v][i], self.options[v][j])
            removed += r
            added += a
        if any(TRAITS[c]["land"] for c in removed + added):
            cards = list(state.cards)
            for c in removed:
                cards.remove(c)
            cards += added
            if sum(TRAITS[c]["land"] for c in cards) > self.mode.lands:  # 基本土地の枚数が負になる
                return -math.inf
            return self.value(*self.mode.total(cards))[0]
        total = state.total
        for c in added:
            total = [x + y for x, y in zip(total, state.table[c])]
        for c in removed:
            total = [x - y for x, y in zip(total, state.table[c])]
        return self.value(total, state.names, state.count)[0]

    def marginals(self, state):
        """カードを1枚加えたとき・抜いたときの値の変化。範囲外のときは罰則も含める。"""
        mode, table, total = self.mode, state.table, state.total
        part = 0 if state.off else 1
        now = (state.key, state.win)[part]
        add, remove = {}, {}
        for c in mode.spells:
            add[c] = self.value([x + y for x, y in zip(total, table[c])], state.names, state.count)[part] - now
        if state.count < mode.lands:
            for c in mode.nonbasic:
                add[c] = self.value(*mode.total(state.cards + [c]))[part] - now
        for c in set(state.cards):
            if TRAITS[c]["land"]:
                cards = list(state.cards)
                cards.remove(c)
                remove[c] = self.value(*mode.total(cards))[part] - now
            else:
                remove[c] = self.value([x - y for x, y in zip(total, table[c])], state.names, state.count)[part] - now
        return add, remove

    def moves(self, state):
        """候補の変更と、1枚ずつの変化の和で見積もった値。

        呪文の枚数が変わる変更は、逆に変わる別の訪問（1〜2か所）の変更と組にして枚数を保つ。
        """
        add, remove = self.marginals(state)
        moves, by_change = [], {d: [] for d in (-2, -1, 1, 2)}
        for v, i in enumerate(state.pick):
            old, base = self.options[v][i], self.spells[v][i]
            here = {d: [] for d in by_change}
            for j, new in enumerate(self.options[v]):
                removed, added = diff(old, new)
                if j == i or any(c not in add for c in added):
                    continue
                guess = sum(map(add.get, added)) + sum(map(remove.get, removed))
                change = self.spells[v][j] - base
                if change:
                    here[change].append((guess, [(v, i, j)]))
                else:
                    moves.append((guess, [(v, i, j)]))
            for d, found in here.items():
                by_change[d] += sorted(found, reverse=True)[:TOP]
        for d in (1, 2):
            moves += [(g1 + g2, c1 + c2) for g1, c1 in by_change[d] for g2, c2 in by_change[-d] if c1[0][0] != c2[0][0]]
        # 2枚変わる変更は、1枚ずつ逆に変わる2か所とも組にする（見積もりの最も高い組だけ）。
        for sign in (1, -1):
            ones = sorted(by_change[-sign], reverse=True)
            for guess, changes in by_change[2 * sign]:
                used = {changes[0][0]}
                for g, c in ones:
                    if c[0][0] not in used:
                        used.add(c[0][0])
                        guess, changes = guess + g, changes + c
                        if len(changes) == 3:
                            moves.append((guess, changes))
                            break
        moves.sort(key=lambda m: -m[0])
        return moves

    def climb(self, pick):
        """見積もりの高い順に変更を確かめ、上がるものを採る。上がらなくなるまで繰り返す。"""
        state = State(self, pick)
        improved = True
        while improved:
            improved = False
            for guess, changes in self.moves(state):
                if guess < -MARGIN:
                    break
                if all(state.pick[v] == i for v, i, _ in changes) and self.evaluate(state, changes) > state.key + 1e-9:
                    pick = list(state.pick)
                    for v, _, j in changes:
                        pick[v] = j
                    state, improved = State(self, pick), True
        return state

    def initial(self):
        """初期デッキ: カードごとの値の和が最大になる取り方（動的計画法）。テーマと構成の範囲は見ない。"""
        mode = self.mode
        table, coef = mode.vectors([]), MODEL["stuck"]["points"]
        value = {}
        for c in mode.spells:
            f = table[c]
            value[c] = (f[0] + mode.per_average * f[1] / mode.size + mode.slope * f[2]
                        + coef * f[mode.stk + table.splits // 2])
        best = [0.0] + [-math.inf] * mode.size  # 呪文の枚数ごとの値の和の最大
        back = []
        for v, options in enumerate(self.options):
            top = [(0.0, self.index[v][()]), (-math.inf, None), (-math.inf, None)]
            for j, o in enumerate(options):
                if o and all(c in value for c in o) and sum(map(value.get, o)) > top[len(o)][0]:
                    top[len(o)] = (sum(map(value.get, o)), j)
            new, arg = [-math.inf] * (mode.size + 1), [None] * (mode.size + 1)
            for k, total in enumerate(best):
                for n, (gain, j) in enumerate(top):
                    if j is not None and k + n <= mode.size and total + gain > new[k + n]:
                        new[k + n], arg[k + n] = total + gain, (k, j)
            best = new
            back.append(arg)
        if best[-1] == -math.inf:
            return None
        pick, k = [], mode.size
        for arg in reversed(back):
            k, j = arg[k]
            pick.append(j)
        return pick[::-1]

    def kick(self, pick, rng):
        """揺さぶり: いくつかの訪問の取り方を無作為に変え、呪文の枚数を戻す。戻せないか、土地が多すぎれば None。"""
        pick = list(pick)
        for _ in range(rng.choice(STRENGTHS)):
            v = rng.randrange(len(pick))
            pick[v] = rng.randrange(len(self.options[v]))
        count = sum(self.spells[v][j] for v, j in enumerate(pick))
        for _ in range(1000):
            if count == self.mode.size:
                lands = sum(len(self.options[v][j]) - self.spells[v][j] for v, j in enumerate(pick))
                return pick if lands <= self.mode.lands else None
            v = rng.randrange(len(pick))
            now = self.spells[v][pick[v]]
            better = [j for j, n in enumerate(self.spells[v]) if (n > now if count < self.mode.size else n < now)]
            if better:
                pick[v] = rng.choice(better)
                count += self.spells[v][pick[v]] - now
        return None


def search(options, seed):
    """訪問ごとの取り方から組める最高デッキ。すべての主な色と土地の枚数の組で山登りし、上位の組だけ揺さぶりとテーマの入れ替えを加える。"""
    rng, seen = random.Random(seed), {c for opts in options for o in opts for c in o}
    searches, results = {}, {}
    for colors in COMBOS:
        for lands in LANDS:
            s = Search(Mode(seen, colors, lands), options)
            pick = s.initial()
            if pick is not None:
                searches[colors, lands], results[colors, lands] = s, s.climb(pick)
    if not results:
        raise ValueError("主な色が1〜2色の40枚のデッキを組めるだけのカードがありません")
    top = max(state.key for state in results.values())
    for key, s in searches.items():
        if results[key].key < top - GAP and results[key].off == 0:
            continue
        best = results[key]
        for _ in range(KICKS):
            pick = s.kick(best.pick, rng)
            state = s.climb(pick) if pick else best
            best = state if state.key > best.key + 1e-9 else best
        # テーマの見返りと素材をまとめて入れ替えないと抜け出せない形があるので、見返りを使わせずに探し直す。
        for t in range(len(THEME)):
            if best.total[s.mode.pay + t]:
                s.ban = t
                banned = s.climb(best.pick)
                s.ban = None
                state = s.climb(banned.pick)
                best = state if state.key > best.key + 1e-9 else best
        results[key] = best
    key = max(results, key=lambda k: results[k].key)
    return searches[key], results[key]


def plan(seen, s, state):
    """訪問ごとに、初回と8手後に取るカード。"""
    out = []
    for v, (visit, j) in enumerate(zip(seen, state.pick)):
        cards = s.options[v][j]
        out.append(cards[::-1] if len(cards) == 2 and cards not in visit.pairs else cards)
    return out


def replay(table, seen, plans):
    """計画どおりに席0が取ったときの、手番ごとのピックと計画した手番。計画のカードがパックになければ ValueError。

    計画のない手番では17Lands の利用者と同じカードを取り、パックになければ ID が最も小さいカードを取る。
    """
    want = {visit.step + k * SEATS: card for visit, cards in zip(seen, plans) for k, card in enumerate(cards)}

    def choose(step, pack):
        if step in want:
            return pack.index(want[step])
        return pack.index(table.picks[step]) if table.picks[step] in pack else pack.index(min(pack))

    return draft(table, choose), want


def solve(table):
    """卓の最高デッキを探し、計画どおりにピックできることと、deck_winrate の推定勝率と一致することを確かめる。"""
    seen = visits(table)
    s, state = search(choices(seen), table.number)
    picks, want = replay(table, seen, plan(seen, s, state))
    ids = s.mode.ids(state.cards, state.split)
    kinds = {i: TRAITS[i] for i in set(ids)}
    checks = {"計画したカードがデッキと一致しません": sorted(want.values()) == sorted(state.cards),
              "構成の範囲に入るデッキがありません": state.off == 0,
              "主な色が違います": main_colors(ids, kinds) == s.mode.colors,
              "推定勝率が deck_winrate と一致しません": abs(evaluate(ids, CARDS, MODEL)[0] - state.win) < 1e-9}
    for message, ok in checks.items():
        if not ok:
            raise AssertionError(f"卓 {table.number}: {message}")
    return s.mode, state, picks, want


def pool_deck(picks):
    """取ったカードだけで組める最高デッキ（基本土地を含む40枚のカードID）と推定勝率。条件と探し方は卓の最高デッキと同じ。

    ほかの取り方と最高デッキを比べるのに使う。None（カードを取れなかった手番）は除く。
    主な色が1〜2色の40枚のデッキか、構成の範囲に入るデッキを組めなければ ValueError。
    """
    s, state = search([[(), (c,)] for c in picks if c is not None], 0)
    if state.off:
        raise ValueError("取ったカードでは、構成の範囲に入るデッキを組めません")
    return s.mode.ids(state.cards, state.split), state.win


def show(table):
    mode, state, picks, want = solve(table)
    ids = mode.ids(state.cards, state.split)
    basics = Counter(NAMES[c][1] for c in ids if c in BASIC_ID.values())
    lines = [f"卓 {table.number}（ドラフト {table.draft_id}）の最高デッキ: {''.join(COLORS[c] for c in mode.colors)}"
             f"・土地{mode.lands}枚（基本土地 {'・'.join(f'{name} {n}枚' for name, n in basics.items())}）",
             report(ids, CARDS, NAMES, MODEL), "",
             "ピック（* はデッキに入れるカード。括弧は、17Lands の利用者が違うカードを取った手番の、利用者のカード）"]
    for step, card in enumerate(picks):
        human = "" if card == table.picks[step] else f"（{NAMES[table.picks[step]][1]}）"
        name = "（取れるカードなし）" if card is None else NAMES[card][1]
        lines.append(f"{step // PACK_SIZE + 1}-{step % PACK_SIZE + 1:<2} {'*' if step in want else ' '} {name}{human}")
    return "\n".join(lines)


def row(table):
    mode, state, _, _ = solve(table)
    ids = mode.ids(state.cards, state.split)
    return table.number, table.draft_id, mode.colors, mode.lands, f"{state.win:.2f}", " ".join(map(str, sorted(ids)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--table", type=int, default=0, help="卓の番号（packs.csv.gz の行の位置、0から数える）。既定は0")
    parser.add_argument("--tables", type=int, default=1,
                        help="卓の数。2以上なら --table からの各卓の結果を CSV で標準出力に書く")
    args = parser.parse_args()
    if args.table < 0:
        parser.error("--table には0以上の整数を渡してください")
    if args.tables == 1:
        try:
            table = load_table(args.table)
        except ValueError as error:
            sys.exit(str(error))
        print(show(table))
        sys.exit()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("table", "draft_id", "colors", "lands", "winrate", "cards"))
    with ProcessPoolExecutor() as pool:
        writer.writerows(pool.map(row, load_tables(args.table, max(args.tables, 0))))
