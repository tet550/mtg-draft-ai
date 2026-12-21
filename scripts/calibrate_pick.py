"""Calibrate frozen TRK residual scores from out-of-fold predictions."""
import argparse
from pathlib import Path

import numpy as np

import fit_residual as model
from archetypes import PAIRS

QUANTILES = [.05, .20, .40, .60, .80, .90, .95]
TAIL = .25


def predict(curve, scores):
    x, y = curve.T
    values = np.interp(scores, x, y)
    # Keep the cost of empty slots at the low end and damp the upper tail.
    return np.clip(values + np.minimum(scores-x[0], 0)
                   + TAIL*np.maximum(scores-x[-1], 0), 0, 1)


def fit_curves(records, scores):
    colors = np.array([row[0] for row in records])
    w, n = np.array([row[2:] for row in records], float).T
    errors = w-n*scores
    curves = {}
    for color in PAIRS:
        m = colors == color
        x = np.unique(np.quantile(scores[m], QUANTILES))
        if len(x) < 2:
            raise ValueError(f'No score variation in {color}')
        y = []
        for q in x:
            weights = np.exp(-.5*((scores-q)/.025)**2)
            pooled = weights @ errors / (weights @ n)
            # Shrink the pair's local error towards the pooled error.
            error = (weights[m] @ errors[m]+1500*pooled)/(weights[m] @ n[m]+1500)
            y.append(q+error)
        dx = np.diff(x)
        slopes = np.clip(np.diff(y)/dx, .2, 1.2)
        curve = np.column_stack([x, y[0]+np.r_[0, np.cumsum(dx*slopes)]])
        # Anchor to this color's game-weighted Premier win rate.
        curve[:,1] += (w[m].sum()-n[m]@predict(curve, scores[m]))/n[m].sum()
        curves[color] = curve
    return curves


def report(events, oof, test_scores, output):
    train = events['PremierDraft']
    curves = fit_curves(train, oof)
    with output.open('w', encoding='utf8') as stream:
        for color, curve in curves.items():
            for x, y in curve:
                print(color, f'{x:.15g}', f'{y:.15g}', file=stream)
    w, n = np.array([r[2:] for r in train]).T
    colors = np.array([r[0] for r in train])
    for color, curve in curves.items():
        m = (colors == color) & (oof >= .65)
        if m.any():
            print(color, m.sum(), n[m].sum(), 'pred/obs/at70',
                  *(round(100*v, 2) for v in (n[m]@oof[m]/n[m].sum(),
                      w[m].sum()/n[m].sum(), predict(curve, .70))))
    test = events['ContenderDraft']+events['TradDraft']
    w, n = np.array([row[2:] for row in test], float).T
    adjusted = np.array([predict(curves[row[0]], p)
                         for row, p in zip(test, test_scores, strict=True)])
    before, half_loss, after = [w*(1-2*p)+n*p*p for p in
                               (test_scores, (test_scores+adjusted)/2, adjusted)]
    cut = len(events['ContenderDraft'])
    for label, mask in [('Contender', np.arange(len(n)) < cut),
                        ('Trad', np.arange(len(n)) >= cut),
                        ('all', n > 0), ('65+', test_scores >= .65)]:
        total = n[mask].sum()
        diff = (after-before)[mask]
        half = 1.96*np.linalg.norm(diff-n[mask]*diff.sum()/total)/total
        print(label, mask.sum(), total, 'Brier before/half/after, delta 95% half-width',
              *(round(v, 8) for v in (before[mask].sum()/total, half_loss[mask].sum()/total, after[mask].sum()/total, half)))


def nested_check(train, folds, oof):
    """Score each outer fold without using its games to fit either stage."""
    adjusted = np.empty_like(oof)
    for outer in range(5):
        inner_scores = np.empty_like(oof)
        for inner in range(5):
            if inner == outer:
                continue
            a = np.flatnonzero((folds != outer) & (folds != inner))
            b = np.flatnonzero(folds == inner)
            result = model.fit([train[j] for j in np.r_[a, b]], len(a))
            inner_scores[b] = result['copies'][len(a):]
        ix = np.flatnonzero(folds != outer)
        curves = fit_curves([train[j] for j in ix], inner_scores[ix])
        for j in np.flatnonzero(folds == outer):
            adjusted[j] = predict(curves[train[j][0]], oof[j])
    w, n = np.array([row[2:] for row in train], float).T
    for threshold in (0, .65, .70):
        m = oof >= threshold
        total = n[m].sum()
        print('Premier nested', threshold, m.sum(), total, 'raw/calibrated/actual',
              oof[m]@n[m]/total, adjusted[m]@n[m]/total, w[m].sum()/total,
              'Brier', *((w*(1-2*p)+n*p*p)[m].sum()/total for p in (oof, (oof+adjusted)/2, adjusted)))


def run(events, nested=False):
    train = events['PremierDraft']
    test = events['ContenderDraft']+events['TradDraft']
    folds = np.random.default_rng(42).permutation(len(train)) % 5
    oof = np.empty(len(train))
    for i in range(5):
        a, b = np.flatnonzero(folds != i), np.flatnonzero(folds == i)
        result = model.fit([train[j] for j in np.r_[a,b]], len(a))
        oof[b] = result['copies'][len(a):]
    if nested:
        nested_check(train, folds, oof)
    scores = model.fit(train+test, len(train))['copies'][len(train):]
    report(events, oof, scores, model.tv.DATA/'pick_calibration.txt')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('premier', type=Path)
    parser.add_argument('trad', type=Path)
    parser.add_argument('--nested', action='store_true', help='Also run nested Premier validation')
    args = parser.parse_args()
    run(model.bench.extract(args.premier, args.trad), args.nested)
