"""Fit TRK additive log-odds and tabulate expected best-23 inputs (NumPy only)."""
import argparse
import json
import struct

import numpy as np

from benchmark_reviews import extract
from trk_cards import CACHE, NAMES, check_rarities
from trk_empirical import DATA, PAIRS, increments, histograms, observations
from type_values import LAND

SCALE = 1_000_000
LAMBDA = 200


def dataset(events):
    rows = []
    for event in ('PremierDraft', 'ContenderDraft', 'TradDraft'):
        for _, deck, wins, games in events[event]:
            if sum(deck.get(s, 0) for s in LAND) == 17:
                rows.append(([deck.get(s, 0) if s not in LAND else 0 for s in NAMES], wins, games))
    x, w, n = (np.asarray(v, dtype=float) for v in zip(*rows))
    if not np.all(x.sum(axis=1) == 23):
        raise ValueError('Expected 23 spells')
    return x, w, n


def fit(x, w, n):
    # Newton iterations on the total binomial loss. No penalty on the intercept.
    z = np.column_stack((np.ones(len(x)), x))
    penalty = np.full(z.shape[1], LAMBDA, dtype=float)
    penalty[0] = 0
    b = np.zeros(z.shape[1])
    for _ in range(30):
        p = 1 / (1 + np.exp(-(z @ b)))
        gradient = z.T @ (n*p - w) + penalty*b
        if np.max(np.abs(gradient)) < 1e-7:
            return np.rint(b*SCALE).astype('<i4')
        hessian = (z.T * (n*p*(1-p))) @ z + np.diag(penalty)
        b -= np.linalg.solve(hessian, gradient)
    raise RuntimeError('Card regression did not converge')


def ranks(weights):
    # 0 is an empty slot. Even the lowest signed coefficient has a positive rank.
    cards = json.loads(CACHE.read_text(encoding='utf8'))
    check_rarities(cards)
    masks = (DATA/'alsa.tsv').read_text(encoding='utf8').splitlines()
    for a, b in PAIRS:
        pair = (1 << a) | (1 << b)
        allowed = []
        for name, line in zip(NAMES, masks, strict=True):
            card, _, _, mask, hybrid = line.split('\t')
            if name != card:
                raise ValueError('Card order mismatch')
            allowed.append(name not in LAND and (not int(mask) & ~pair or
                           (hybrid == '1' and bool(int(mask) & pair))))
        levels = np.unique(weights[allowed])
        ids = np.zeros(len(NAMES)+1, dtype='<u2')
        ids[:-1] = np.where(allowed, 1+np.searchsorted(levels, weights), 0)
        future = ids.copy()
        for i, name in enumerate(NAMES):
            if cards[name]['rarity'] not in ('common', 'uncommon'):
                future[i] = 0
        yield levels, ids, future


def export(b, packs):
    if not 0 < len(packs) <= 65535:
        raise ValueError('Unexpected draft count')
    # Row interning avoids storing identical tails for rare-only thresholds.
    tables = []
    for levels, _, future in ranks(b[1:]):
        picks = increments(future[packs])
        tables.append(histograms(picks, len(levels)))
    rows, indices = np.unique(np.concatenate(tables, axis=1).reshape(-1, 24),
                              axis=0, return_inverse=True)
    if len(rows) >= 65536:
        raise ValueError('Too many histograms')
    header = struct.pack('<4sHH', b'LOG1', len(packs), len(rows))
    blob = header + b.tobytes() + indices.astype('<u2').tobytes() + rows.astype('<u2').tobytes()
    (DATA/'individual.bin').write_bytes(blob)
    print(len(packs), 'drafts,', len(rows), 'histograms,', len(blob), 'bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('premier')
    parser.add_argument('trad')
    args = parser.parse_args()
    X, W, N = dataset(extract(args.premier, args.trad))
    beta = fit(X, W, N)
    print(len(X), 'decks,', int(N.sum()), 'games, intercept', beta[0]/SCALE)
    export(beta, observations())
