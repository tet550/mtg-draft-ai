"""Freeze the reviewed balanced column and the prior calibration for Rust."""
import argparse
from pathlib import Path

import archetypes as ar
import benchmark_reviews as bench
import type_values as tv
from trk_cards import NAMES


def rows():
    cards = ar.cards()
    types = sorted({t for c in cards.values() for t in c.get('types',[])})
    assert len(types)<=128
    matrices = [tv.matrix(NAMES,c) for c in ar.PAIRS]
    plans = list(ar.PLANS)
    for n in NAMES:
        c = cards[n]
        if c['kind']=='land':
            yield '-'
            continue
        flags = [sum(1<<i for i,k in enumerate(plans) if role in ar.index()[n].get(k,()))
                 for role in ('source','payoff')]
        mask = sum(1<<types.index(t) for t in set(c.get('types',[]))) if 'nonborg' in c['tags'] else 0
        def grades(key):
            return ''.join(format(int(m[n][key]['balanced']*2),'x') for m in matrices)
        extra = [f'{i}={grades(k)}' for i,k in enumerate(plans) if k in tv.TABLE[n]]
        yield ' '.join([str(flags[0]),str(flags[1]),str(mask),grades('all'),*extra])


def calibration(train,excess):
    # The design of benchmark_reviews plus excess mana, without looking at either test set.
    coef = bench.calibrate(train,-6,excess)
    yield ' '.join(ar.PAIRS)
    yield ' '.join(f'{v:.10f}' for v in coef)
    for k,(_,color,*_) in ar.PLANS.items():
        pair = color.rstrip('+')
        yield f'{k} {ar.PAIRS.index(pair) if pair in ar.PAIRS else 10} %d %d'%ar.LIMITS[k]


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--premier',type=Path)
    args = parser.parse_args()
    (tv.DATA/'pick_cards.txt').write_text('\n'.join(rows())+'\n',encoding='utf8')
    if args.premier:
        import numpy as np
        _,events = bench.games(args.premier,bench.SHA256)
        train = np.array([bench.features(c,d)+[w,n] for c,d,w,n in events['PremierDraft']])
        excess = np.array([bench.excess(d) for _,d,_,_ in events['PremierDraft']])
        (tv.DATA/'pick_model.txt').write_text('\n'.join(calibration(train,excess))+'\n',encoding='utf8')
