"""土地の枚数による勝率の差を、同じデッキの中の引きの違いから計算する（NumPyが必要）。

引くカードは無作為なので、土地を引いた試合と呪文を引いた試合の差が、土地と呪文の価値の差になる。
結果と、計算のしかたを確かめた記録は archive/land_value.md を参照。
"""
import numpy as np

from deck_winrate import land_terms

DECKS = (15, 16, 17, 18)  # 集計する40枚デッキの土地の枚数
LANDS = (14, 15, 16, 17, 18)  # 勝率を計算する土地の枚数
HANDS = (2, 3, 4)  # 別々に計算する初手の土地の枚数。ほかの初手には、全部の初手をまとめた割合を使う
WEIGHTS = (0, 2.6, 2.8, 3.0, 3.2, 3.4, 9)  # 土地以外の平均マナ総量の区切り
MULLIGAN = .14  # 土地が1枚多いとマリガンが減る分の、勝率の差（ポイント）。引きの違いには表れないため、別に加える
LIBRARY, SEEN = 33, 19  # 初手を除いた枚数と、見た土地の枚数の上限
SHAPE = (2, 8, len(DECKS), 2, LIBRARY, SEEN)  # 試合の状態: 先後・初手の土地・デッキの土地・勝敗・ドロー枚数・見た土地


def states(games, decks, land):
    """試合ごとの状態の番号。集計しない試合は -1。"""
    lands = [sum(land[i] for i in ids) if len(ids) == 40 else 0 for ids in decks]
    rows = []
    for g in games:
        hand, drawn = ([land[int(i)] for i in g[key].split()] for key in ("hand", "drawn"))
        rows.append((int(g["on_play"]), sum(hand), lands[g["deck"]], g["y"], len(drawn), sum(hand) + sum(drawn)))
    on_play, hand, lands, won, draws, seen = np.array(rows).T
    used = np.isin(lands, DECKS) & (draws < LIBRARY)
    out = np.full(len(games), -1)
    out[used] = np.ravel_multi_index([x[used] for x in (on_play, hand, lands - DECKS[0], won, draws, seen)], SHAPE)
    return out


def opening_hands(state):
    """先後・土地の枚数ごとの、初手の土地の枚数の分布。16枚と17枚は実測で、ほかは2つの比を延ばして求める。"""
    count = np.bincount(state, minlength=np.prod(SHAPE)).reshape(SHAPE).sum((3, 4, 5))
    few, many = (np.log(x / x.sum(1, keepdims=True) + 1e-5) for x in (count[:, :, DECKS.index(n)] for n in (16, 17)))
    share = np.stack([np.exp(few + (many - few) * (n - 16)) for n in LANDS], 1)
    return share / share.sum(-1, keepdims=True)


def shift(x):
    """土地を1枚引いて、見た土地が1枚増えた状態へ移す。"""
    return np.concatenate([np.zeros_like(x[..., :1]), x[..., :-1]], -1)


def smooth(x):
    """となりの状態（ドロー枚数・見た土地が1枚違い）との平均。"""
    for axis in (-1, -2):
        x = np.moveaxis(x, axis, -1)
        x = np.moveaxis((shift(x) + 2 * x + shift(x[..., ::-1])[..., ::-1]) / 4, -1, axis)
    return x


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


def win_rates(state, weights, opening):
    """土地の枚数を LANDS にしたときの勝率（%）。weights の行（試合ごとの重み）ごとに計算する。"""
    count = np.stack([np.bincount(state, w, np.prod(SHAPE)) for w in weights]).reshape(-1, *SHAPE)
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


def land_points(state, average, weights):
    """平均的な呪文と土地を入れ替えたときの、17枚との勝率の差（ポイント）を表す land_terms の係数。weights の行ごとに求める。"""
    opening, x, y, size = opening_hands(state[state >= 0]), [], [], []
    for low, high in zip(WEIGHTS, WEIGHTS[1:]):
        m = (state >= 0) & (average >= low) & (average < high)
        rates = win_rates(state[m], weights[:, m], opening)
        x.append(np.stack(land_terms(np.array(LANDS), average[m].mean()), 1))
        y.append(rates - rates[:, [LANDS.index(17)]] + MULLIGAN * (np.array(LANDS) - 17))
        size += [m.sum() ** .5] * len(LANDS)
    x, y, size = np.concatenate(x), np.concatenate(y, 1), np.array(size)
    return np.linalg.lstsq(x * size[:, None], (y * size).T, rcond=None)[0].T
