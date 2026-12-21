"""Fit TRK pick adjustments on PremierDraft. Evaluation events never enter the fit."""
import argparse
from pathlib import Path

import numpy as np

import benchmark_reviews as bench
import type_values as tv
from archetypes import PAIRS, PLANS
from trk_cards import NAMES

# Second, third, fourth and later copies. Units are prior balanced grades.
# Repeated expensive finishers and duplicate legends are harder to deploy.
# Basic landcycling and useful ETBs soften those penalties.
COPY = {
    "Horta": (-.25, -.5, -.75),
    "Armus, Skin of Evil": (-.5, -1, -1.5),
    "L'Rell, Fierce Visionary": (-.25, -.75, -1),
    "Gul Dukat, Colonial Prefect": (-.75, -1.25, -1.5),
    "Silicate Surveyor": (-.25, -.5, -.75),
    "Cha'DIch Investigator": (-.25, -.5, -.75),
    "Reckless Impulse": (-.25, -.5, -.75),
    "Commander Raffi Musiker": (0, -.25, -.5),
}
KEYS = [*PLANS, 'none']
INDEX = {name: i for i, name in enumerate(NAMES)}
PRIOR = np.array([[tv.TABLE.get(name, {}).get(k, tv.TABLE.get(name, {}).get('all', {}))
                   .get('balanced', 0.) for k in KEYS] for name in NAMES])
OFFSETS = np.array([[0., *COPY.get(name, (0., 0., 0.))] for name in NAMES])


def features(records):
    counts = np.zeros((len(records), len(NAMES)), dtype=np.uint8)
    groups = []
    for i, (color, deck, _, _) in enumerate(records):
        spells = {k: v for k, v in deck.items() if k in tv.TABLE}
        for name, copies in spells.items():
            counts[i, INDEX[name]] = copies
        plan = bench.classify(color, spells)[1] or 'none'
        groups.append(PAIRS.index(color)*len(KEYS) + KEYS.index(plan))
    return counts, np.array(groups)


def copies(counts):
    # Slot 4 is reused once for every copy beyond the third.
    return np.stack([counts >= 1, counts >= 2, counts >= 3,
                     np.maximum(counts.astype(int)-3, 0)], axis=2).astype(float)


def calibrate(g, x, w, n, train):
    """Fit the same 500-draft slope shrinkage as --shrink, from raw priors."""
    table = {}
    for pair in range(len(PAIRS)):
        same = g//len(KEYS) == pair
        for plan in [-1, *range(len(KEYS))]:
            key = pair*len(KEYS) + plan
            select = same if plan == -1 else g == key
            m = select & train
            if plan != -1 and m.sum() < 100:
                table[key] = fallback
                continue
            p = w[m].sum()/n[m].sum()
            mu = np.average(x[m], weights=n[m])
            sd = np.sqrt(np.average((x[m]-mu)**2, weights=n[m]))
            if not (p > 0 and sd > 0):
                raise ValueError(f'Invalid baseline for {PAIRS[pair]} / {plan}')
            z = (x[m]-mu)/sd
            slope = z @ (w[m]-p*n[m])/w[m].sum()
            entry = (m.sum(), p, mu, sd, slope)
            if plan == -1:
                fallback = entry
            else:
                table[key] = entry
    size, p, mu, sd, slope = np.array(list(map(table.get, range(len(PAIRS)*len(KEYS))))).T
    f = (p/sd)[g]*(x-mu[g])
    common = f[train] @ (w-n*p[g])[train] / (f[train] @ (n*f)[train])
    scale = p/sd * (size*slope+500*common)/(size+500)
    return p-scale*mu, scale


def fit(records, train_size, dest=None):
    if not 0 < train_size <= len(records):
        raise ValueError('Invalid training split')
    counts, g = features(records)
    w, n = np.array([r[2:] for r in records], float).T
    t = np.arange(len(g)) < train_size
    slots = copies(counts)
    lengths = counts.sum(1)
    if np.any(lengths == 0):
        raise ValueError('Expected nonland spells')
    grade = (np.einsum('ij,ij->i', counts, PRIOR.T[g % len(KEYS)]) +
             np.einsum('ijk,jk->i', slots, OFFSETS)) / lengths
    intercept, scale = calibrate(g, grade, w, n, t)
    base = intercept[g] + scale[g]*grade
    predictions = {'prior': base}
    # Scale to 23 spells and center within the same color/plan reference
    # population as the original mean. Rare plans fall back to the whole pair.
    x = np.column_stack([counts, slots.reshape(len(g), -1)])*(23/lengths[:, None])
    means = np.zeros((len(intercept), x.shape[1]))
    for pair in range(len(PAIRS)):
        same = (g//len(KEYS) == pair) & t
        fallback = np.average(x[same], weights=n[same], axis=0)
        for j in range(len(KEYS)):
            key = pair*len(KEYS)+j
            m = t & (g == key)
            means[key] = np.average(x[m], weights=n[m], axis=0) if m.sum() >= 100 else fallback
    x -= means[g]
    used = np.flatnonzero(np.any(x[:train_size], axis=0))
    design = x[:train_size, used]
    gram = design.T @ (design*n[:train_size, None])
    rhs = design.T @ (w-n*base)[:train_size]
    for name, weight in [('common', None), ('copies', 10000.)]:
        k = (used < len(NAMES)).sum() if weight is None else len(used)
        penalty = np.where(used[:k] < len(NAMES), 1000., weight or 0.)
        beta = np.zeros(x.shape[1])
        beta[used[:k]] = np.linalg.solve(gram[:k, :k]+np.diag(penalty), rhs[:k])
        predictions[name] = np.clip(base+x@beta, 0, 1)
    if dest:
        # Columns follow PLANS, none, grade offsets, then residuals. The
        # exported intercept includes the weighted mean adjustment.
        marginal = beta[:len(NAMES), None] + beta[len(NAMES):].reshape(-1, 4)
        with Path(dest).open('w', encoding='utf8') as stream:
            np.savetxt(stream, np.column_stack([intercept-means@beta, scale]), fmt='%.12g')
            np.savetxt(stream, np.column_stack([PRIOR, OFFSETS, marginal]), fmt='%.12g')
    return predictions


def run(events):
    train = events['PremierDraft']
    test = events['ContenderDraft'] + events['TradDraft']
    out = fit(train+test, len(train), tv.DATA/'pick_residual.txt')
    groups = {}
    for line in (tv.DATA/'pick_relative.txt').read_text().splitlines()[1:]:
        c, k, _, p, mu, sd, _, a = line.split()
        groups[c, k] = tuple(map(float, (p, mu, sd, a)))
    old = []
    for c, d, _, _ in test:
        key = bench.classify(c, d)[1] or 'none'
        p, mu, sd, a = groups.get((c, key), groups[c, '*'])
        old.append(p*(1+a*(bench.features(c, d)[-3]-mu)/sd))
    w, n = np.array([r[2:] for r in test], float).T
    for name, prob in [('shrink', np.array(old)), *out.items()]:
        y = prob[-len(test):]
        loss = w*(1-2*y)+n*y*y
        cut = len(events['ContenderDraft'])
        print(name, *(round(loss[s].sum()/n[s].sum(), 7)
                     for s in [slice(None,cut), slice(cut,None), slice(None)]))
        if name == 'shrink':
            ref = loss
        delta = (loss-ref).sum()/n.sum()
        print('delta vs shrink, approx 95% half-width', delta,
              1.96*np.linalg.norm(loss-ref-n*delta)/n.sum())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('premier', type=Path)
    parser.add_argument('trad', type=Path)
    args = parser.parse_args()
    run(bench.extract(args.premier, args.trad))
