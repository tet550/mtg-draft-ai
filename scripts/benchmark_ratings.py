"""Reproduce the score comparison with a pinned 17Lands snapshot."""
from collections import Counter, defaultdict
import argparse
import json
from math import comb
from pathlib import Path

from benchmark_tempo import extract, matched, measure
from ratings import DATA, features, reference, score
from trk_cards import NAMES


def comparison(rows, simulations):
    raw = [features(Counter(NAMES[i] for i in r[-1]), sim)
           for r,sim in zip(rows, simulations, strict=True)]
    ref = reference(raw)
    scores = [score(v,ref) for v in raw]
    return raw, ref, scores


def rates(rows, values):
    groups = defaultdict(list)
    for i,row in enumerate(rows):
        groups[row[0]].append(i)
    bins = [[] for _ in range(5)]
    for group in groups.values():
        group.sort(key=values.__getitem__)
        for q,ids in enumerate(bins):
            ids.extend(group[q*len(group)//5:(q+1)*len(group)//5])
    return [round(100*sum(rows[i][3] for i in ids)/sum(rows[i][4] for i in ids),2) for ids in bins]


def points(scores, key, pair):
    a,b = (scores[i][key] for i in pair)
    return float(a>b)+.5*(a==b)


def report(rows, raw, scores):
    pairs = matched(rows)
    br = [p for p in pairs if rows[p[0]][0]=='BR']
    other = [p for p in pairs if rows[p[0]][0]!='BR']
    close = [(a,b) for a,b in pairs if abs(raw[a]['quality']-raw[b]['quality'])<=.15]
    # Additional comparison, excluding both decks of every original pair.
    used = {i for p in pairs for i in p}
    groups = defaultdict(lambda:([],[]))
    for i,(color,rank,skill,w,_,_) in enumerate(rows):
        if i not in used and rank and skill and float(skill)>=.35 and w in (1,2,3,5,6):
            groups[color,rank,skill][int(w<5)].append(i)
    extra = [p for a,b in groups.values() for p in zip(a,b)]
    sets = (pairs, br, other, close, extra)
    print('decks',len(rows),'games',sum(r[4] for r in rows))
    print('columns: all, BR, non-BR, ALSA gap <= .15, disjoint 5-6 vs 1-3, within-color quintile win %')
    print('pairs',*[len(s) for s in sets])
    for key in ('t2_interaction','t3_interaction','t2_response','t2_then_t3_response'):
        print(key,*[sum(points(raw,key,p) for p in s) for s in sets],
              rates(rows,[v[key] for v in raw]))
    for key in scores[0]:
        print(key,*[sum(points(scores,key,p) for p in s) for s in sets],
              rates(rows,[s[key] for s in scores]))
    for label,subset in [('all',pairs),('disjoint',extra)]:
        split = sum(points(scores,'pressure',p) != points(scores,'attrition',p) for p in subset)
        print(label, 'pressure vs attrition disagreements', split, '/', len(subset))
        shifts = Counter(points(scores,'overall',p)-points(scores,'alsa',p) for p in subset)
        m = shifts[1]+shifts[-1]
        pvalue = min(1, 2*sum(comb(m,k) for k in range(min(shifts[1],shifts[-1])+1))/2**m)
        print(label,'ALSA -> overall',dict(shifts),'exact two-sided p (excluding ties)',pvalue)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot',type=Path)
    parser.add_argument('--write-reference',action='store_true')
    args = parser.parse_args()
    rows = list(extract(args.snapshot))
    raw, ref, scores = comparison(rows,measure(rows,10000))
    if args.write_reference:
        (DATA/'reference.json').write_text(json.dumps(ref,indent=2)+'\n',encoding='utf8')
    report(rows,raw,scores)
