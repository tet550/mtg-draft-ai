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


def calibration(train):
    import numpy as np
    # Use the exact design of benchmark_reviews, without looking at either test set.
    coef = bench.calibrate(train,-6)
    yield ' '.join(ar.PAIRS)
    yield ' '.join(f'{v:.10f}' for v in coef)
    for k,(_,color,*_) in ar.PLANS.items():
        pair = color.rstrip('+')
        yield f'{k} {ar.PAIRS.index(pair) if pair in ar.PAIRS else 10} %d %d'%ar.LIMITS[k]


def relative(train, records):
    """Weighted standardization and slope estimation on PremierDraft only."""
    import numpy as np
    x,w,n = train[:,[-5,-2,-1]].T
    colors = np.array([c for c,_,_,_ in records])
    plans = np.array([bench.classify(c,d)[1] or 'none' for c,d,_,_ in records])
    fallback = {}
    groups = {}
    f = np.empty_like(x)
    base = np.empty_like(x)
    for color in ar.PAIRS:
        same = colors==color
        for key in ['*',*ar.PLANS,'none']:
            mask = same if key=='*' else same & (plans==key)
            size = int(mask.sum())
            if key!='*' and size<100:
                p,mu,sd,_ = fallback[color]
            else:
                p = w[mask].sum()/n[mask].sum()
                mu = np.average(x[mask],weights=n[mask])
                sd = np.sqrt(np.average((x[mask]-mu)**2,weights=n[mask]))
                if sd<=0 or p<=0:
                    raise ValueError(f'Unusable group {color} {key}')
                z = (x[mask]-mu)/sd
                alpha = z@(w[mask]-p*n[mask])/w[mask].sum()
                groups[color,key] = (size,p,mu,sd,alpha)
                if key=='*':
                    fallback[color] = (p,mu,sd,alpha)
                    continue
            base[mask] = p
            f[mask] = p*(x[mask]-mu)/sd
    common = (f@(w-n*base))/(f@(f*n))
    yield f'{common:.12f}'
    for (color,key),(size,p,mu,sd,alpha) in groups.items():
        shrunk = (size*alpha+500*common)/(size+500)
        yield f'{color} {key} {size} {p:.12f} {mu:.12f} {sd:.12f} {alpha:.12f} {shrunk:.12f}'


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--premier',type=Path)
    args = parser.parse_args()
    (tv.DATA/'pick_cards.txt').write_text('\n'.join(rows())+'\n',encoding='utf8')
    if args.premier:
        import numpy as np
        _,events = bench.games(args.premier,bench.SHA256)
        train = np.array([bench.features(c,d)+[w,n] for c,d,w,n in events['PremierDraft']])
        (tv.DATA/'pick_model.txt').write_text('\n'.join(calibration(train))+'\n',encoding='utf8')
        (tv.DATA/'pick_relative.txt').write_text('\n'.join(relative(train,events['PremierDraft']))+'\n',encoding='utf8')
