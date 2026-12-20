"""TRK-v2 evaluation, independent of the runtime prior code."""
import argparse
from collections import defaultdict
from pathlib import Path
from statistics import correlation, fmean, stdev
from math import sqrt

from build_card_stats import rows, GAMES
from card_metrics import filtered, nonlands
from card_value import KINDS
from conditional import prior, RULE, LEVELS
from legacy_conditions import Support
from trk_cards import NAMES


def card_report():
    for minimum in (100,500,1000):
        data = filtered(('gih','alsa'),1)
        names = [n for n in nonlands() if data[n]['gih'][1]>=minimum and data[n]['alsa'][0] is not None]
        y = [data[n]['gih'][0] for n in names]
        print('GIH minimum',minimum,'cards',len(names))
        for key in ('original','base','negative_alsa'):
            x = [prior(n)[key] if key!='negative_alsa' else -data[n]['alsa'][0] for n in names]
            mx,my = fmean(x),fmean(y)
            slope = sum((a-mx)*(b-my) for a,b in zip(x,y))/sum((a-mx)**2 for a in x)
            delta = [100*abs(b-my-slope*(a-mx)) for a,b in zip(x,y)]
            print(key,round(correlation(x,y),4),'MAE pp',round(fmean(delta),3),'gap>=5',sum(z>=5 for z in delta))


def extract(path):
    it = rows(path,GAMES)
    h = next(it)
    cols = [(i,h.index('deck_'+n),h.index('opening_hand_'+n),h.index('drawn_'+n))
            for i,n in enumerate(NAMES)]
    fields = [h.index(k) for k in ('draft_id','draft_time','rank','main_colors','user_game_win_rate_bucket','won')]
    for r in it:
        yield tuple(r[k] for k in fields),[(i,int(r[d]),int(r[o])+int(r[g])) for i,d,o,g in cols if r[d]!='0']


def deck_report(games):
    events = {}
    tiers = defaultdict(lambda:[0,0])
    for (draft,date,rank,color,skill,won),items in games:
        key = tuple((i,n) for i,n,_ in items)
        if draft not in events:
            events[draft] = [key,(rank,color,skill),0,0,defaultdict(int)]
        row = events[draft]
        if key!=row[0]:
            row[0] = None
            continue
        row[2] += won=='True'
        row[3] += 1
        for i,_,drawn in items:
            if drawn:
                row[4][i,won=='True'] += drawn
    groups = defaultdict(list)
    all_rows = []
    outcomes = []
    for key,group,w,n,seen in events.values():
        if not key or sum(v for _,v in key)!=40 or not (w==7 and n<=9 or w<7 and n-w==3):
            continue
        deck = {NAMES[i]:v for i,v in key}
        s = Support(deck,deck=True)
        sums = [0,0,0]
        total = 0
        for i,v in key:
            name = NAMES[i]
            if KINDS[name]=='land':
                continue
            level = s.level(name)
            values = prior(name)
            for j,k in enumerate(('original','base',level)):
                sums[j] += v*values[k]
            total += v
            if name in RULE:
                for won in (False,True):
                    tiers[name,level][int(won)] += seen.get((i,won),0)
        if not total:
            continue
        line = [x/total for x in sums]+[w/n]
        all_rows.append(line)
        if all(group) and float(group[2])>=.35:
            groups[group].append(line)
            outcomes.append((group,w,line))
    centered = []
    for group in groups.values():
        if len(group)>1:
            means = list(map(fmean,zip(*group)))
            centered.extend([[x-m for x,m in zip(row,means)] for row in group])
    for label,sample in [('complete',all_rows),('within rank/color/skill',centered)]:
        *xs,y = zip(*sample)
        print(label,len(sample),'original, base, contextual',*[round(correlation(x,y),4) for x in xs])
    # Pair by input order within each stratum, without reusing either deck.
    used = set()
    combined = []
    for high,low in [({7},{0,1,2}),({5,6},{1,2,3})]:
        buckets = defaultdict(lambda:([],[]))
        for i,(group,w,line) in enumerate(outcomes):
            if i not in used and w in high|low:
                buckets[group][int(w in low)].append(i)
        pairs = [p for a,b in buckets.values() for p in zip(a,b)]
        used.update(i for pair in pairs for i in pair)
        def points(k):
            def value(i):
                return round(outcomes[i][2][k],8)
            return [(value(i)>value(j))+.5*(value(i)==value(j)) for i,j in pairs]
        scores = [points(k) for k in range(3)]
        combined.extend(zip(*scores))
        print('wins',sorted(high),'pairs',len(pairs),'hits',*map(sum,scores))
    for reference in (0,1):
        diff = [s[2]-s[reference] for s in combined]
        center = 100*fmean(diff)
        margin = 196*stdev(diff)/sqrt(len(diff))
        print('paired change vs',('original','base')[reference],'pp, approx 95% interval',
              *[round(x,3) for x in (center,center-margin,center+margin)])
    differences = []
    for name in RULE:
        def rate(level):
            loss,win = tiers[name,level]
            return win/(win+loss) if win+loss>=100 else None
        low,high = rate('floor'),rate('ceiling')
        if low is not None and high is not None:
            differences.append(high-low)
    if differences:
        print('GIH n>=100 at both ends:',len(differences),'higher:',sum(d>0 for d in differences),
              'mean pp:',round(fmean(differences)*100,2))
    return tiers


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--games',type=Path)
    args = p.parse_args()
    card_report()
    if args.games:
        tiers = deck_report(extract(args.games))
        print('card, tier, GIH count, GIH win %')
        for name in RULE:
            for level in LEVELS:
                losses,wins = tiers[name,level]
                if losses+wins:
                    print(name,level,losses+wins,round(100*wins/(losses+wins),2),sep='\t')
