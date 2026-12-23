"""TRK 17-land Premier calibration and paired out-of-fold curve diagnostics."""
import argparse
from math import comb
from pathlib import Path
import subprocess

import numpy as np

import benchmark_reviews as bench
import tempo
from curve_groups import cv, report

CAP = 8.1
from trk_cards import ROOT

DATA = ROOT / 'data/trk'


def features(deck, cards, table):
    counts = [0]*6
    multiple = 0
    for name, copies in deck.items():
        if name not in cards:
            continue
        mv, cost, flags = cards[name]
        counts[mv-1 if 1 <= mv <= 5 and 'X' not in flags else 5] += copies
        if mv <= 4 and len(cost) > 1:
            multiple += copies
    assert sum(counts) == 23
    index = sum(comb(sum(counts[:i])+i-1, i) for i in range(1, 6))
    return [*table[index], multiple]


def compare_mana(events, extra):
    mask = [len(set(d) & set(bench.ar.BASICS)) == 2 and
            not set(d) & (bench.tv.LAND-set(bench.ar.BASICS)) for _, d, _, _ in events]
    decks = [[tempo.IDS[name] for name, q in d.items() for _ in range(q)]
             for (_, d, _, _), ok in zip(events, mask) if ok]
    actual = np.array([sum(a['mana_spent'] for a in r.values())/2
                       for r in tempo.simulate(decks, 42, 2000)])
    approx, multiple = extra[mask, 0], extra[mask, 2]
    for label, keep in [('all', multiple >= 0), ('low', multiple <= 1), ('high', multiple >= 4)]:
        a, b = approx[keep], actual[keep]
        print(label, len(a), 'corr', np.corrcoef(a, b)[0, 1],
              'bias', (a-b).mean(), 'MAE', np.abs(a-b).mean())


def heldout(records, cards, table, weights):
    events = [r for r in records if sum(q for n, q in r[1].items() if n in bench.tv.LAND) == 17]
    rows = np.array([bench.features(c, d)+[w, n] for c, d, w, n in events])
    extra = np.array([features(d, cards, table) for _, d, _, _ in events])
    delta = np.minimum(extra[:, 0]-CAP, 0)
    w, n = rows[:, -2:].T
    for label, beta in weights.items():
        design = bench.design(rows, -6)
        logits = (design if len(beta) == design.shape[1] else np.column_stack((design, delta))) @ beta
        print(label, len(rows), int(n.sum()), 'loss/1000',
              np.sum(n*np.logaddexp(0, logits)-w*logits)*1000/n.sum())


def run(records, simulate, export, tests=None, rates=None):
    events = [r for r in records if sum(q for n, q in r[1].items() if n in bench.tv.LAND) == 17]
    binary = ROOT / 'target/release/draft-cli'
    table = np.frombuffer(subprocess.check_output([binary, 'trk-curve-table']),
                          dtype='<f4').reshape(98280, 2)
    lines = (DATA/'deck.tsv').read_text(encoding='utf8').splitlines()
    cards = {n: (int(m), cost, flags) for n, k, m, cost, _, flags in
             (line.split('\t') for line in lines) if k != 'land'}
    rows = np.array([bench.features(c, d)+[w, n] for c, d, w, n in events])
    extra = np.array([features(d, cards, table) for _, d, _, _ in events])
    print(len(events), 'decks', int(rows[:, -1].sum()), 'games')
    if simulate:
        compare_mana(events, extra)
    t = extra[:, 0]
    if rates:
        plan = np.array([bench.classify(c, d)[1] or 'none' for c, d, _, _ in events])
        report(rows, t, plan, CAP, rates)
    x = bench.design(rows, -6)
    w, n = rows[:, -2:].T
    print('no mana', cv(x, w, n), 'uncapped', cv(np.column_stack((x, t)), w, n))
    for cap in np.arange(65, 86)/10:
        delta = np.minimum(t-cap, 0)
        print(cap, 'step, linear, quadratic',
              *[cv(np.column_stack((x, term)), w, n)
                for term in (delta < 0, delta, -delta**2)])
    weights = bench.calibrate(rows, -6, np.minimum(t-CAP, 0))
    for label, test in (tests or {}).items():
        print(label)
        heldout(test, cards, table, {'local': bench.calibrate(rows, -6), 'curve': weights})
    if export:
        export.write_text(' '.join(f'{v:.10f}' for v in [*weights, CAP])+'\n', encoding='utf8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('premier', type=Path)
    parser.add_argument('--simulate', action='store_true')
    parser.add_argument('--export', type=Path)
    parser.add_argument('--trad', type=Path)
    parser.add_argument('--rates', type=Path)
    args = parser.parse_args()
    data = (bench.extract(args.premier, args.trad) if args.trad else
            bench.games(args.premier, bench.SHA256)[1])
    run(data.pop('PremierDraft'), args.simulate, args.export,
        {k: v for k, v in data.items() if k in ('ContenderDraft', 'TradDraft')}, args.rates)
