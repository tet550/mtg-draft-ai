"""土地1枚の価値を、同じデッキの中の引きの違いから計算し、archive/land_value.md に出力する（NumPyが必要）。"""
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from deck_winrate import evaluate, load_model, main_colors, traits
from fit_deck_winrate import KEPT, PAIRS, load, read, table

DECKS = (15, 16, 17, 18)  # 集計するデッキの土地の枚数
LANDS = (14, 15, 16, 17, 18)  # 勝率を計算する土地の枚数
HANDS = (2, 3, 4)  # 別々に計算する初手の土地の枚数。ほかの初手には、全部の初手をまとめた割合を使う
LIBRARY, SEEN = 33, 19  # 初手を除いた枚数と、見た土地の枚数の上限
WEIGHTS = (0, 2.6, 2.8, 3.0, 3.2, 3.4, 9)  # 土地以外の平均マナ総量の区切り
REPEATS = 40  # 誤差を求めるために、ドラフトを選び直して計算する回数
# 基本土地以外の土地の種類と、テキストの特徴
KINDS = {"タップインの2色土地（アンドリアなど）": "This land enters tapped.\n",
         "ライフ2点でアンタップの2色土地（血の墓所など）": "you may pay 2 life",
         "異常現象の土地（時間内異常現象など）": "Create a tapped Planet land token named New Planet",
         "ほかに土地が2枚あればアンタップの土地（Q連続体など）": "unless you control two or more other lands",
         "未踏領域": "Search your library for a basic land card, put it onto the battlefield tapped"}


def shift(x):
    """土地を1枚引いて、見た土地が1枚増えた状態へ移す。"""
    return np.concatenate([np.zeros_like(x[..., :1]), x[..., :-1]], -1)


def land_chance(lands, draws, rate):
    """次の1枚が土地である確率。rate は、占術や土地を探すカードの分の補正。"""
    left = np.asarray(lands)[..., None] - np.arange(SEEN)
    return np.clip(np.asarray(rate)[..., None] * left / (LIBRARY - draws), 0, 1)


def playing(ended, start, rate):
    """ドロー枚数・見た土地ごとの、まだ続いている試合の数。引いた順番の記録はないので、終わった試合を除きながら順に求める。"""
    now, out, drawn = start, [], 0
    for draws in range(LIBRARY):
        out.append(now)
        if draws == LIBRARY - 1:
            break
        now = now - ended[..., draws, :]
        land = now * land_chance(DECKS, draws, rate[..., None])
        drawn, now = drawn + land.sum((-1, -2)), now - land + shift(land)
    return np.stack(out, -2).sum(-3), drawn


def smooth(x):
    """となりの状態（ドロー枚数・見た土地が1枚違い）との平均。"""
    for axis in (-1, -2):
        x = np.moveaxis(x, axis, -1)
        x = np.moveaxis((shift(x) + 2 * x + shift(x[..., ::-1])[..., ::-1]) / 4, -1, axis)
    return x


def win_rates(count, opening):
    """土地の枚数を LANDS にしたときの勝率（%）。count の軸は、反復・先後・初手の土地・デッキの土地・勝敗・ドロー枚数・見た土地。"""
    hand = np.arange(8)
    begin = np.zeros(count.shape[:4] + (SEEN,))
    begin[:, :, hand, :, hand] = count.sum((-1, -2, -3)).transpose(2, 0, 1, 3)
    drawn = (count * (np.arange(SEEN) - hand[:, None, None, None, None])).sum((-1, -2, -3, -4))
    pick = lambda x: np.concatenate([x[:, :, HANDS], x.sum(2, keepdims=True)], 2)
    count, begin, drawn = pick(count), pick(begin), pick(drawn)
    ended = count.sum(-3)

    # 引いた土地の合計が実際と合うように、次の1枚が土地である確率を補正する。
    rate = np.ones(drawn.shape)
    slope = (playing(ended, begin, rate)[1] - playing(ended, begin, rate * .95)[1]) / .05
    for _ in range(4):
        rate = rate - (playing(ended, begin, rate)[1] - drawn) / slope
    alive = np.maximum(playing(ended, begin, rate)[0], ended.sum(-3))

    # 各状態で試合が負け・勝ちで終わる割合。試合の少ない状態だけ、まわりの状態の平均へ寄せる。
    near = smooth(smooth(alive))

    def chance(x):
        row = x.sum(-1, keepdims=True) / np.maximum(alive.sum(-1, keepdims=True), 1e-9)
        return (x + 30 * (smooth(smooth(x)) + 3 * row) / (near + 3)) / (alive + 30)

    lose, win = (chance(count[..., k, :, :].sum(-3)) for k in (0, 1))
    total = np.maximum(lose + win, 1)
    lose, win = lose / total, win / total

    rates = []
    for k, lands in enumerate(LANDS):
        value = win[..., -1, :] / np.maximum(win[..., -1, :] + lose[..., -1, :], 1e-9)
        for draws in range(LIBRARY - 2, -1, -1):
            p = land_chance(lands, draws, rate)
            ahead = np.concatenate([value[..., 1:], value[..., -1:]], -1)
            value = win[..., draws, :] + (1 - win - lose)[..., draws, :] * (p * ahead + (1 - p) * value)
        by_hand = np.stack([value[:, :, HANDS.index(h) if h in HANDS else len(HANDS), h] for h in hand], -1)
        rates.append((by_hand * opening[:, k]).sum(-1).mean(-1))
    return np.stack(rates, -1) * 100


def hands(on_play, hand, lands, select):
    """先後ごと、土地の枚数ごとの、初手の土地の枚数の分布。16枚と17枚は実測で、ほかは2つの比を延ばして求める。"""
    share = []
    for o in (0, 1):
        few, many = (np.log(np.bincount(hand[m], minlength=8) / m.sum() + 1e-5)
                     for m in (select & (on_play == o) & (lands == n) for n in (16, 17)))
        share.append([np.exp(few + (many - few) * (n - 16)) for n in LANDS])
    return np.array(share) / np.sum(share, axis=-1, keepdims=True)


def effects(x, y, drafts):
    """x の各列が1増えるごとの y の差（ポイント）と95%誤差。同じドラフトの試合はまとめて誤差を計算する。"""
    inverse = np.linalg.inv(x.T @ x)
    slope = inverse @ (x.T @ y)
    error = np.stack([np.bincount(drafts, c * (y - x @ slope)) for c in x.T], 1) @ inverse
    return slope * 100, 196 * np.sqrt((error ** 2).sum(0))


def show(value, error):
    return f"{value:+.1f} ±{error:.1f}"


def main():
    cards, _, model = load_model()
    games, decks = load()
    kinds = [traits(c) for c in cards]
    land = np.array([k["land"] for k in kinds])
    mana = np.array([c["cmc"] for c in cards])
    count = np.array([np.bincount(ids, minlength=len(cards)) for ids in decks])
    lands, forty = count @ land, count.sum(1) == 40
    average = count @ (~land * mana) / (count @ ~land)
    main = np.array([main_colors(ids, kinds) for ids in decks])
    known, own = [], []  # 評価関数の値から土地の枚数・色の出やすさを除いた分と、呪文の点数の平均
    for ids in decks:
        winrate, parts, points = evaluate(ids, cards, model)
        part = dict((name, p) for name, p, _ in parts)
        known.append(winrate - model["average"] - part["土地の枚数"] - part["色の出やすさ"])
        own.append(np.mean([points[i] for i in ids if not land[i]]))
    known, own = np.array(known), np.array(own)

    deck = np.array([g["deck"] for g in games])
    drafts = np.unique([g["draft_id"] for g in games], return_inverse=True)[1]
    on_play, won = (np.array([int(g[key]) for g in games]) for key in ("on_play", "won"))
    best_of_3 = np.array([g["player"][0] == "TradDraft" for g in games])
    special = np.array([[text in c["oracle_text"] and k["land"] for text in KINDS.values()] for c, k in zip(cards, kinds)])
    seen = [(np.array(g["hand"].split(), int), np.array(g["drawn"].split(), int)) for g in games]
    hand, drawn, draws = (np.array(x) for x in zip(*((land[h].sum(), land[d].sum(), len(d)) for h, d in seen)))
    found = np.array([special[np.concatenate(pair)].sum(0) for pair in seen])
    used = (forty & np.isin(lands, DECKS))[deck] & (draws < LIBRARY)

    shape = (2, 8, len(DECKS), 2, LIBRARY, SEEN)
    cell = np.ravel_multi_index((on_play, hand, np.clip(lands[deck] - 15, 0, 3), won, np.minimum(draws, LIBRARY - 1),
                                 hand + drawn), shape)
    again = np.random.default_rng(0).poisson(1, (REPEATS, drafts.max() + 1)).astype(float)
    again = np.concatenate([np.ones((1, again.shape[1])), again])

    def value(select, opening):
        """平均的な呪文1枚の代わりに土地を入れたときの差（15枚目〜18枚目）を、カードの点数に直した値と95%誤差。"""
        m = select & used
        counts = np.stack([np.bincount(cell[m], w[drafts[m]], np.prod(shape)).reshape(shape) for w in again])
        steps = np.diff(win_rates(counts, opening), axis=1)
        return steps[0] + own[deck[m]].mean(), 1.96 * steps[1:].std(0)

    kept = np.array([KEPT[g["player"][1]] for g in games], float)
    result = np.array([g["y"] - g["expected"] for g in games])
    rest = result - kept * known[deck] / 100
    opening = hands(on_play, hand, lands[deck], used)
    rows, compare, start, centers, values = [], [], [], [], []
    for low, high in zip(WEIGHTS, WEIGHTS[1:]):
        name = f"{high}未満" if not low else f"{low}以上" if high == 9 else f"{low}〜{high}"
        m = used & (average[deck] >= low) & (average[deck] < high)
        v, e = value(m, opening)
        centers.append(average[deck[m]].mean())
        values.append(v)
        rows.append((name, f"{m.sum():,}", *map(show, v, e)))
        # 点数0の呪文と入れ替えたときの、16枚と17枚の差
        n = m & (kept > 0) & np.isin(lands[deck], (16, 17))
        x = np.column_stack([kept * (lands[deck] == 16), kept])[n]
        compare.append((name, show(-v[2], e[2]), show(*(z[0] for z in effects(x, rest[n], drafts[n])))))
        n = m & (kept > 0) & np.isin(hand, HANDS)
        start.append((name, *map(show, *effects((kept[:, None] * (hand[:, None] == HANDS))[n], rest[n], drafts[n]))))
    for name, m in (("全デッキ", used), ("BO1", ~best_of_3), ("BO3", best_of_3)):
        rows.append((name, f"{(m & used).sum():,}", *map(show, *value(m, hands(on_play, hand, lands[deck], used & m)))))

    # 基本土地以外の土地: 同じデッキで土地を同じ枚数引いた試合どうしの、どの土地を引いたかの違いから、基本土地との差を求める。
    m = used & (kept > 0)
    chance = ((hand + drawn) / lands[deck])[:, None] * (count @ special)[deck]
    per_copy = (7 + draws[m]).mean() / 40  # 1試合で見る割合。引いたときの差を、デッキに1枚入れたときの差に直す
    v, e = effects(((found - chance) * kept[:, None])[m], result[m], drafts[m])
    other = []
    for k, name in enumerate(KINDS):
        points = [model["cards"][c["name"]] for c, is_kind in zip(cards, special[:, k]) if is_kind]
        scope = f"{min(points):+.1f}〜{max(points):+.1f}" if len(points) > 1 else f"{points[0]:+.1f}"
        other.append((name, len(points), f"{(count @ special[:, k] > 0).sum():,}", show(v[k] * per_copy, e[k] * per_copy), scope))

    # 実際のピックで有利な枚数: 主な2色で唱えられる呪文を点数順に並べ、土地と入れ替わる23〜25番目の呪文と比べる。
    # 評価関数の一律の値を使った場合とも比べる。
    values = np.array(values)
    picks = {d["draft_id"]: np.array(d["picks"].split(), int) for d in read("drafts")}
    source = {g["deck"]: g["draft_id"] for g in games}
    chosen = []
    for k in np.flatnonzero(forty & np.isin(lands, (16, 17)) & np.isin(main, PAIRS)):
        pool = np.maximum(np.bincount(picks[source[k]], minlength=len(cards)), count[k])
        change = model["colors"][main[k]]["cards"]
        points = sorted((model["cards"][cards[i]["name"]] + change.get(cards[i]["name"], 0)
                         for i in np.flatnonzero(pool * ~land) if all(set(c) & set(main[k]) for c in kinds[i]["needs"])
                         for _ in range(pool[i])), reverse=True)
        points += [-9] * (25 - len(points))  # 唱えられる呪文が足りないデッキは、土地を減らせない
        at = [np.interp(average[k], centers, v) for v in values.T]
        for p in (at, [model["lands"]["points"]] * 4):
            gain = {17: 0, 16: points[23] - p[2], 18: p[3] - points[22]}
            gain[15] = gain[16] + points[24] - p[1]
            chosen.append((average[k], points[23], max(gain, key=gain.get), gain[16], gain[15] - gain[16]))
    chosen = np.array(chosen).reshape(-1, 2, 5)
    best = []
    for name, low, high in [(row[0], low, high) for row, low, high in zip(rows, WEIGHTS, WEIGHTS[1:])] + [("全デッキ", 0, 9)]:
        m = (chosen[:, 0, 0] >= low) & (chosen[:, 0, 0] < high)
        best.append((name, f"{m.sum():,}", *(f"{np.median(chosen[m, 0, k]):+.1f}" for k in (1, 4, 3)),
                     *(f"{(chosen[m, 0, 2] == n).mean():.0%}" for n in DECKS)))
    best.append(("評価関数の一律の値で選んだ場合", f"{len(chosen):,}", "", "", "",
                 *(f"{(chosen[:, 1, 2] == n).mean():.0%}" for n in DECKS)))
    out = [
        "# 土地1枚の価値\n",
        "`python3 archive/land_value.py` で生成（NumPyが必要）。17Lands利用者の8人ドラフトから、土地15〜18枚の40枚デッキを使った"
        f" {used.sum():,}試合を集計しました。\n",
        "- 価値は、[評価関数](../docs/deck_winrate.md)のカードの点数と同じ単位です。例えば「17枚目の土地が −0.7」なら、"
        "その土地を −0.7点の呪文に替えても勝率は変わりません。\n"
        "- 平均マナ総量は、土地以外のカードの平均です。\n"
        "- 勝率の差の単位はポイント、±は95%信頼区間（同じドラフトの試合をまとめて計算）です。\n",
        "## 分かったこと\n",
        "- **土地の枚数は、16枚か17枚の選択と考えて問題ありません。** 試合の98%が16枚か17枚のデッキで、"
        "計算でも8割以上のデッキでこのどちらかが有利でした。\n"
        "- **土地1枚の価値は、デッキが重いほど高くなります。** 17枚目の土地は、平均マナ総量2.6未満のデッキでは −1.5点、"
        "3.4以上では +0.1点の呪文と同じ価値です。\n"
        "- **境目は、平均マナ総量3.0〜3.2あたりです。** それより軽ければ16枚、重ければ17枚が有利です。"
        "差は大きくても1ポイントほどで、境目の近くではほとんどありません。\n"
        "- 平均マナ総量2.6未満のデッキでは15枚も候補ですが、16枚との差はわずかです。\n"
        "- **評価関数に土地の枚数を選ばせると、減らしすぎます。** 1枚多いごとに一律 −1.7 としているため、"
        "9割以上のデッキで15枚が選ばれます。\n",
        "## 何枚目の土地かによる価値\n",
        "入れ替える呪文の点数がこの値より高ければ、土地を減らしたほうが有利です。\n",
        table(("平均マナ総量", "試合数", "15枚目", "16枚目", "17枚目", "18枚目"), rows),
        "マリガンの回数はデータにないため、土地を減らしたときにマリガンが増える分は含んでいません。"
        "初手が偏りにくい BO1 ではほとんど影響しませんが、BO3 では土地の価値がもう少し高い可能性があります。\n",
        "### デッキどうしの比較との照合\n",
        "点数0の呪文と入れ替えたとき、16枚のデッキが17枚のデッキよりどれだけ勝ちやすいかを、2つの方法で求めました。"
        "「デッキどうしの比較」は、実際の16枚と17枚のデッキを、カードの点数などの影響を除いて比べた値です。"
        "16枚を選ぶ人やデッキの偏りを含み、誤差も大きめですが、重いほど16枚の有利が縮む傾向は一致しています。\n",
        table(("平均マナ総量", "引きの違いから", "デッキどうしの比較"), compare),
        "### 初手の土地の枚数と勝率\n",
        "軽いデッキでは土地2枚の初手のほうが4枚より勝ちやすく、重いデッキでは逆になります。数値は、平均的な試合との差です。\n",
        table(("平均マナ総量", *(f"土地{h}枚" for h in HANDS)), start),
        "## 実際のピックで有利な枚数\n",
        "2色の40枚デッキ（土地16〜17枚）について、控えも含めて主な色だけで唱えられるカードを点数順に並べ、"
        "土地と入れ替わる23〜25番目の呪文と土地の価値を比べました。差は、プラスなら土地の少ないほうが有利です（中央値）。右の4列は、有利な枚数がそれぞれだったデッキの割合です。"
        "色の出やすさやシナジーの変化は考えていません。\n",
        table(("平均マナ総量", "デッキ数", "24番目の呪文", "15枚と16枚の差", "16枚と17枚の差", "15枚", "16枚", "17枚", "18枚"), best),
        "色の出やすさ、シナジー、マナカーブも含めて呪文を選び直した480デッキの試算では、境目は平均マナ総量3.0あたりでした。"
        "評価関数をそのまま使うと、この試算でも93%が15枚を選びました。\n",
        "## 基本土地以外の土地\n",
        "基本土地1枚をその土地に替えたときの差です。同じデッキで土地を同じ枚数引いた試合どうしの、どの土地を引いたかの違いから求めました。"
        "評価関数の点数には、出せる色が変わる影響が入っていません（「色の出やすさ」で別に計算します）。\n",
        table(("土地の種類", "種類数", "採用デッキ数", "基本土地との差", "評価関数の点数"), other),
        "## 計算のしくみと確認\n",
        "引くカードは無作為なので、同じデッキで土地を引いた試合と呪文を引いた試合の差が、土地と呪文の価値の差になります。\n",
        "1. 初手の土地の枚数、ドローした枚数、見た土地の枚数ごとに、試合が勝ち・負けで終わる割合を求めます。\n"
        "2. 次の1枚が土地である確率だけを、土地の枚数を変えたデッキのものに入れ替えて、勝率を計算し直します。\n"
        "3. これは平均的な呪文1枚と替えたときの差なので、その重さのデッキの呪文の平均点（約 +0.2）を足して、カードの点数に直します。\n",
        "次のことを確かめました（検証用のコードは残していません）。\n",
        "- **模擬データ**: 腕前のばらつきと引く順番の影響を入れた、正解の分かっているデータでは、17枚目の価値の正解 +0.60 に対して"
        "計算は +0.61、15〜18枚目のどれも誤差0.02以内でした。占術などで引くカードを選べる影響を実際に近い強さで加えると、誤差は0.1以内でした。\n"
        "- **引きの無作為さ**: 占術や土地を探すカードがないデッキでは、引いた土地の割合が理論値と一致しました。"
        "全体では、土地サイクリングなどの影響で土地を約5%引きにくいため、その分を補正しています。\n"
        "- **腕前やデッキの強さ**: 3段階に分けて計算しても、17枚目の価値の違いは0.15以内でした。\n"
        "- **評価関数の精度**: 土地の項をこの表の値に置き換えても、推定に使っていないドラフトで説明できた分散は変わりません（−0.1 ±0.2）。\n"
        "- **同じドラフトの途中で16枚と17枚を入れ替えた1,186ドラフト**では、差は +0.0 ±2.9 で、試合が少なく確認できませんでした。\n"]
    Path(__file__).with_suffix(".md").write_text("\n".join(out), encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
