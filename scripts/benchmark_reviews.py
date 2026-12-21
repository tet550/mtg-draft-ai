"""Paired TRK deck proxy evaluation on events excluded from Premier reviews."""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
from pathlib import Path

import archetypes as ar
import type_values as tv
from benchmark_tempo import SHA256
from trk_cards import NAMES

TRAD = 'f03deb6e08e5a4b400d7a4bc4ce9c6b8e52c48ee0249049689bef494eca3898a'


def games(path, digest):
    with open(path,'rb') as stream:
        if hashlib.file_digest(stream,'sha256').hexdigest()!=digest:
            raise ValueError('Different snapshot: '+str(path))
    events = defaultdict(dict)
    ids = defaultdict(set)
    with gzip.open(path,'rt',encoding='utf-8-sig',newline='') as stream:
        rows = csv.reader(stream)
        h = next(rows)
        cols = [(h.index('deck_'+n),n) for n in NAMES]
        fields = [h.index(k) for k in ('event_type','draft_id','match_number','game_number',
                                       'main_colors','splash_colors','won')]
        for row in rows:
            event,d,m,g,c,s,w = (row[i] for i in fields)
            ids[event].add(d)
            if g!='1':
                continue
            record = events[event].setdefault(d,[None,0,0])
            record[1] += int(w=='True')
            record[2] += 1
            if m=='1' and len(c)==2 and not s:
                deck = {n:int(row[i]) for i,n in cols if row[i]!='0'}
                if sum(deck.values())==40:
                    record[0] = (ar.pair(c),deck)
    return ids,{event:[(*first,w,n) for first,w,n in drafts.values() if first]
                for event,drafts in events.items()}


def extract(premier,trad):
    ids,events = games(premier,SHA256)
    more,other = games(trad,TRAD)
    if (ids['PremierDraft'] & ids['ContenderDraft'] or
            (ids['PremierDraft']|ids['ContenderDraft']) & more['TradDraft']):
        raise ValueError('Draft overlap')
    return {**events,**other}


def classify(color,deck):
    counts = ar.profile(deck)
    matched = ar.matches(counts)
    # A single plan, independent of observed wins and grades.
    plan = max(matched,key=lambda k:(ar.PLANS[k][1].rstrip('+')==color,
                                    counts[k]['payoff'],-list(ar.PLANS).index(k)),default=None)
    return matched,plan


def features(color,deck):
    matched,plan = classify(color,deck)
    values = tv.matrix(deck,color)
    total = sum(deck[n] for n in values)
    means = [0.]*6
    for n,rows in values.items():
        row = rows.get(plan,rows['all'])
        for j,p in enumerate(tv.POSTURES):
            means[2*j] += deck[n]*row.get('prior',row)[p]
            means[2*j+1] += deck[n]*row[p]
    return [int(color==c) for c in ar.PAIRS]+[int(k in matched) for k in ar.PLANS]+[v/total for v in means]


def design(rows,col):
    import numpy as np
    x = rows[:,:-8]
    return x if col is None else np.column_stack((x,rows[:,col]-3))


def calibrate(train,col):
    import numpy as np
    w,n = train[:,-2:].T
    x = design(train,col)
    beta = np.zeros(x.shape[1])
    for _ in range(20):
        p = 1/(1+np.exp(-x@beta))
        h = x.T @ ((n*p*(1-p))[:,None]*x)
        step = np.linalg.solve(h,x.T@(w-n*p))
        beta += step
        if abs(step).max()<1e-9:
            break
    return beta


def predictions(train,test):
    import numpy as np
    for col in [None,*range(-8,-2)]:
        beta = calibrate(train,col)
        yield 1/(1+np.exp(-design(test,col)@beta))
        if col in (-8,-6,-4):
            yield 1/(1+np.exp(-design(test,col+1)@beta))


def ranks(x):
    import numpy as np
    _,inv,counts = np.unique(x,return_inverse=True,return_counts=True)
    return (counts.cumsum()-(counts-1)/2)[inv]


def metrics(w,n,p):
    import numpy as np
    loss = w*(1-p)**2+(n-w)*p**2
    return (loss.sum()/n.sum(),np.mean(abs(w/n-p))*100,
            np.corrcoef(w/n,p)[0,1],np.corrcoef(ranks(w/n),ranks(p))[0,1],loss)


def interval(change,n):
    import numpy as np
    rng = np.random.default_rng(42)
    idx = rng.integers(len(n),size=(5000,len(n)))
    return np.quantile(change[idx].sum(axis=1)/n[idx].sum(axis=1),[.025,.975])


def relative_predictions(events):
    """Apply the same frozen groups and fallback as the Rust picker."""
    import numpy as np
    common,*lines = (tv.DATA/'pick_relative.txt').read_text().splitlines()
    groups = {(c,k):list(map(float,stats)) for c,k,*stats in (line.split() for line in lines)}
    result = []
    for event in ('ContenderDraft','TradDraft'):
        for color,deck,w,n in events[event]:
            _,plan = classify(color,deck)
            _,p,mu,sd,_,slope = groups.get((color,plan or 'none'),groups[color,'*'])
            z = (features(color,deck)[-3]-mu)/sd
            result.append([p*(1+float(common)*z),p*(1+slope*z)])
    return np.clip(np.array(result).T,0,1)


def run(events):
    import numpy as np
    arrays = {k:np.array([features(c,d)+[w,n] for c,d,w,n in rows]) for k,rows in events.items()}
    for label in ('ContenderDraft','TradDraft','combined'):
        test = np.vstack([arrays[k] for k in ('ContenderDraft','TradDraft')]) if label=='combined' else arrays[label]
        w,n = test[:,-2:].T
        print(label,len(n),int(n.sum()),w.sum()/n.sum())
        preds = list(predictions(arrays['PremierDraft'],test))
        base = metrics(w,n,preds[0])
        print('Brier, MAE pp, Pearson, Spearman')
        print('color+plans',*[round(float(v),7) for v in base[:4]])
        for i,mode in enumerate(tv.POSTURES):
            p,frozen,q = preds[3*i+1:3*i+4]
            print(mode,'changed decks',int(np.count_nonzero(p!=frozen)))
            a = metrics(w,n,p)
            for name,prob in [('prior',p),('fixed',frozen),('refit',q)]:
                b = metrics(w,n,prob)
                print(name,*[round(float(v),7) for v in b[:4]],
                      'predicted',round(float(n@prob/n.sum()),5))
                if name!='prior':
                    print('Brier delta',round(float(b[0]-a[0]),8),
                          'CI',interval(b[-1]-a[-1],n),
                          'mean abs shift pp',round(float(abs(p-prob).mean()*100),4))

    common,shrunk = relative_predictions(events)
    print('Combined relative models: Brier, MAE pp, Pearson, Spearman')
    losses = []
    for name,prob in [('common',common),('shrunk',shrunk)]:
        result = metrics(w,n,prob)
        print(name,*[round(float(v),7) for v in result[:4]])
        losses.append(result[-1])
    print('Shrunk minus common Brier CI',interval(losses[1]-losses[0],n))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('premier',type=Path)
    parser.add_argument('traditional',type=Path)
    args = parser.parse_args()
    run(extract(args.premier,args.traditional))
