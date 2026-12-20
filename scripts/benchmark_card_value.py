"""Compare frozen TRK card priors with completed Premier events."""
from collections import Counter, defaultdict
from pathlib import Path
from statistics import correlation, fmean
import argparse
from benchmark_tempo import extract, matched
from card_value import evaluate, PARTS, DATA
from ratings import roles, ALSA, LAND
from trk_cards import NAMES


def metrics(row):
    deck = Counter(NAMES[i] for i in row[-1])
    old = roles(deck)
    return dict(evaluate(deck)['mean'],
                resources=sum(old[k] for k in ('extra','engine','discard')),
                negative_alsa=-fmean(ALSA[n] for n in deck.elements() if n not in LAND))


def report(rows):
    pairs = matched(rows)
    used = {i for pair in pairs for i in pair}
    extra = defaultdict(lambda:([],[]))
    groups = defaultdict(list)
    for i,(color,rank,skill,w,_,_) in enumerate(rows):
        if rank and skill and float(skill)>=.35:
            groups[color,rank,skill].append(i)
            if i not in used and w in (1,2,3,5,6):
                extra[color,rank,skill][int(w<5)].append(i)
    other = [p for a,b in extra.values() for p in zip(a,b)]
    def center(x):
        for group in groups.values():
            if len(group)>1:
                mean = fmean(x[i] for i in group)
                yield from (x[i]-mean for i in group)
    values = list(map(metrics,rows))
    y = [r[3]/r[4] for r in rows]
    cy = list(center(y))
    print('decks, games, centered, pairs, extra:',len(rows),sum(r[4] for r in rows),
          len(cy),len(pairs),len(other))
    costs = [int(line.split('\t')[2]) for line in (DATA/'deck.tsv').read_text(encoding='utf8').splitlines()]
    mana = [fmean(costs[i] for i in row[-1] if NAMES[i] not in LAND) for row in rows]
    print('r(gross, mana), r(mana, win):',correlation([v['gross'] for v in values],mana),correlation(mana,y))
    print('metric mean r within 7wins 5-6wins combined')
    for k in (*PARTS,'gross','grade','resources','negative_alsa'):
        x = [v[k] for v in values]
        def hits(ps):
            return sum((x[i]>x[j])+.5*(x[i]==x[j]) for i,j in ps)
        print(k,round(fmean(x),4),round(correlation(x,y),4),
              round(correlation(list(center(x)),cy),4),hits(pairs),hits(other),hits(pairs+other))


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot',type=Path)
    report(list(extract(parser.parse_args().snapshot)))
