"""Aggregate 17Lands PremierDraft snapshots by copy, without player identifiers."""
import argparse
import csv
import gzip
import hashlib
from pathlib import Path
from benchmark_tempo import SHA256 as GAMES
from import_trk import SHA256 as DRAFTS
from trk_cards import ROOT, NAMES


def rows(path, digest):
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != digest:
            raise ValueError(f'Unexpected TRK snapshot: {path}')
    with gzip.open(path, 'rt', encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        header = next(reader)
        event = header.index('event_type')
        yield header
        yield from (r for r in reader if r[event]=='PremierDraft')


def aggregate(games, drafts, names=NAMES):
    h = next(games)
    won = h.index('won')
    cols = [(n,h.index('deck_'+n),h.index('opening_hand_'+n),h.index('drawn_'+n)) for n in names]
    counts = {n:[0]*8 for n in names}
    for r in games:
        win = int(r[won]=='True')
        for name,d,o,g in cols:
            if r[d]=='0':
                continue
            oh, gd = int(r[o]), int(r[g])
            unseen = max(0,int(r[d])-oh-gd)
            a = counts[name]
            for i,num in ((0,oh),(2,gd),(4,unseen)):
                a[i] += num
                a[i+1] += win*num
    h = next(drafts)
    pick, pos = h.index('pick'), h.index('pick_number')
    for r in drafts:
        a = counts[r[pick]]
        a[6] += 1
        a[7] += int(r[pos])+1
    return counts


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('games', type=Path)
    p.add_argument('--drafts', type=Path, default=ROOT/'data/raw/trk.csv.gz')
    args = p.parse_args()
    data = aggregate(rows(args.games,GAMES),rows(args.drafts,DRAFTS))
    with (ROOT/'data/trk/card_stats.tsv').open('w',encoding='utf8',newline='') as f:
        w = csv.writer(f, delimiter='\t', lineterminator='\n')
        w.writerow('name oh oh_wins gd gd_wins gnd gnd_wins taken pick_sum'.split())
        w.writerows([n,*a] for n,a in data.items())
