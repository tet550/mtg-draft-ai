"""Build unlabeled reference distributions from complete TRK events."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from pathlib import Path
from statistics import fmean, pvariance

from benchmark_tempo import extract
from trk_cards import CACHE, NAMES, ROOT
import judge
import ratings
import strategy
import tempo


def init_worker(trials):
    global details, draws
    details = json.loads(CACHE.read_text(encoding='utf8'))
    draws = list(judge.sample(42, trials))


def measure_one(item):
    (color, _, _, _, _, ids), simulation = item
    cards = [NAMES[i] for i in ids]
    deck = Counter(cards)
    side = judge.profile(deck, details, draws, cards)
    side['tempo'] = simulation
    profile = ratings.evaluate(deck, simulation)
    side['axes'] = {k:profile[k] for k in ratings.GROUPS}
    values = {}
    for key, (_, v) in strategy.raw_metrics(side).items():
        if isinstance(v, dict):
            for seat,x in v.items():
                values[key,seat] = x
        else:
            values[key,'both'] = v
    return color, values


def aggregate(rows, simulations, trials, workers, output):
    columns = defaultdict(list)
    with ProcessPoolExecutor(workers, initializer=init_worker, initargs=(trials,)) as pool:
        for color, values in pool.map(measure_one, zip(rows, simulations, strict=True), chunksize=12):
            for (key,seat), x in values.items():
                if x is not None:
                    for group in ('all', color):
                        columns[group,key,seat].append(x)
    with output.open('w', encoding='utf8', newline='') as f:
        out = csv.writer(f,delimiter='\t',lineterminator='\n')
        out.writerow(['group','metric','side','n','mean','variance'])
        for key, values in sorted(columns.items()):
            out.writerow([*key,len(values),format(fmean(values),'.12g'),format(pvariance(values),'.12g')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    rows = list(extract(args.snapshot))
    sims = tempo.simulate([row[-1] for row in rows], 42, 10000, combat=True)
    aggregate(rows, sims, 10000, args.workers, ROOT/'data/trk/distribution.tsv')
