"""Descriptive curve screening and TRK strategy coverage, no fitted parameters."""
import argparse
from collections import Counter
from pathlib import Path
from benchmark_tempo import extract
from trk_cards import NAMES
import fit


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('games',type=Path)
    parser.add_argument('--seed',type=int,default=42)
    parser.add_argument('--trials',type=int,default=2000)
    parser.add_argument('--min-mana',type=float,default=6.5)
    args = parser.parse_args()
    rows = list(extract(args.games))
    decks = {i:Counter(NAMES[n] for n in row[-1]) for i,row in enumerate(rows)}
    gate = fit.gate(decks,args.seed,args.trials,args.min_mana)
    rejected = set(gate['rejected'])
    passed = set(decks)-rejected

    def report(name, ids):
        wins = [rows[i][3] for i in ids]
        games = sum(rows[i][4] for i in ids)
        print(name,len(ids),sum(wins),games,sum(w>=5 for w in wins),wins.count(7))

    print('group decks wins games 5+ 7')
    report('rebuild',rejected)
    report('pass',passed)
    # Predeclare the UR reference. No retrospective best-plan selection.
    ur = {i:fit.profile(decks[i],reviewed=False) for i in passed if set(rows[i][0])==set('UR')}
    full = {i for i,d in ur.items() if d['fit']['spells']['pct']==100}
    report('spells_full',full)
    report('spells_short',ur.keys()-full)


if __name__=='__main__':
    main()
