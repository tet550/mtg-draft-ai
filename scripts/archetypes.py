"""TRK color pairs, strategy roles and the 17Lands color/strategy aggregate."""
import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
import gzip
import hashlib
from itertools import combinations
import json
from pathlib import Path

from trk_cards import CACHE, NAMES, ROOT, check_rarities
from trk_deck import features
from trk_mechanics import PLANS, tags

DATA = ROOT/'data/trk/archetypes.tsv'
# 17Lands TRK PremierDraftCombined game data, 2026-12-08 snapshot.
SHA256 = 'adc19bf9aedd603b5e0d441788b8a3610445ba2616dd4003bc3f70fbdbae2841'
PAIRS = tuple(a+b for a,b in combinations('WUBRG',2))
# Historical cohort definitions only. Never choose a grade from a threshold.
LIMITS = dict(station=(10,3),borg=(6,2),dilemma=(5,2),sacrifice=(3,2),
              landfall=(2,3),counters=(4,2),spells=(9,2),graveyard=(3,1),
              power8=(5,2),worlds=(6,1),beam=(4,2),federation=(6,1),tokens=(4,1))
BASICS = dict(zip(('Plains','Island','Swamp','Mountain','Forest'),'WUBRG'))


@lru_cache(maxsize=1)
def cards():
    details = json.loads(CACHE.read_text(encoding='utf8'))
    check_rarities(details)
    result = {}
    for name in NAMES:
        c = details[name]
        kind,mv,_ = features(c)
        color = ''.join(x for x in 'WUBRG' if x in c['colors']) or 'C'
        item = dict(kind=kind,mv=mv,color=color,rarity=c['rarity'],hybrid='/' in c.get('manaCost',''),tags=tags(c))
        if kind=='creature':
            item.update(power=c['power'],toughness=c['toughness'],
                        types=c['type'].partition(' — ')[2].split())
        result[name] = item
    return result


def eligible_card(item,pair):
    colors = set(item['color'])-{'C'}
    return item['kind']!='land' and (colors<=pair or (item['hybrid'] and bool(colors & pair)))


def pair(text):
    key = ''.join(c for c in 'WUBRG' if c in text.upper())
    if len(text)!=2 or key not in PAIRS:
        raise ValueError('Expected a two-color pair such as UR')
    return key


@lru_cache(maxsize=1)
def index():
    by_name = {}
    for name,c in cards().items():
        tags = c['tags']
        by_name[name] = {k:tuple(r for r,t in [('source',a),('payoff',b)] if t in tags)
                         for k,(_,_,a,b,_) in PLANS.items() if a in tags or b in tags}
    return by_name


def profile(pool):
    counts = defaultdict(Counter)
    types = set()
    table = cards()
    roles = index()
    for name,n in pool.items():
        for key,sides in roles[name].items():
            for side in sides:
                counts[key][side] += 1 if (key,side)==('worlds','source') else n
        if 'nonborg' in table[name]['tags']:
            types.update(table[name]['types'])
    counts['federation']['source'] = len(types)
    return counts


def matches(counts):
    return [k for k,v in counts.items() if v['source']>=LIMITS[k][0] and v['payoff']>=LIMITS[k][1]]


def rows(path):
    with path.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise ValueError(f'Unexpected TRK snapshot: {path}')
    with gzip.open(path, 'rt', encoding='utf-8-sig', newline='') as f:
        reader = csv.reader(f)
        header = next(reader)
        event = header.index('event_type')
        yield header
        yield from (r for r in reader if r[event]=='PremierDraft')


def games(path):
    it = rows(path)
    h = next(it)
    cols = [(i,h.index('deck_'+n),h.index('opening_hand_'+n),h.index('drawn_'+n)) for i,n in enumerate(NAMES)]
    fields = [h.index(k) for k in ('draft_id','main_colors','splash_colors','won')]
    for r in it:
        d,c,s,w = (r[i] for i in fields)
        if len(c)==2 and not s:
            yield d,c,w=='True',[(i,int(r[j]),int(r[o])+int(r[g])) for i,j,o,g in cols if r[j]!='0']


def aggregate(records):
    groups = defaultdict(lambda:[set(),0,0])
    stats = defaultdict(lambda:[0]*4)
    roles = index()
    table = cards()
    @lru_cache(maxsize=2048)
    def classify(key):
        return matches(profile(dict(key)))
    for draft,color,won,deck in records:
        color = pair(color)
        key = tuple((NAMES[i],qty) for i,qty,_ in deck)
        if sum(q for _,q in key)!=40:
            continue
        labels = ['all',*classify(key)]
        for label in labels:
            row = groups[color,label]
            row[0].add(draft)
            row[1] += 1
            row[2] += won
        for i,n,drawn in deck:
            name = NAMES[i]
            if table[name]['kind']=='land':
                continue
            unseen = max(0,n-drawn)
            for label in labels:
                if label!='all' and label not in roles[name]:
                    continue
                a = stats[color,label,i]
                a[0] += drawn
                a[1] += won*drawn
                a[2] += unseen
                a[3] += won*unseen
    return {k:(len(d),n,w) for k,(d,n,w) in groups.items()},stats


def save(result,path):
    groups,stats = result
    with path.open('w',encoding='utf8',newline='') as f:
        w = csv.writer(f,delimiter='\t',lineterminator='\n')
        w.writerow('color plan card_id drafts games wins gih gih_wins gnd gnd_wins'.split())
        for (color,label),values in sorted(groups.items()):
            w.writerow([color,label,-1,*values,0,0,0,0])
        for (color,label,i),values in sorted(stats.items()):
            w.writerow([color,label,i,0,0,0,*values])


@lru_cache(maxsize=1)
def load():
    groups,stats = {},{}
    with DATA.open(encoding='utf8') as f:
        it = csv.reader(f,delimiter='\t')
        next(it)
        for color,label,i,*values in it:
            numbers = tuple(map(int,values))
            if i=='-1':
                groups[color,label] = numbers[:3]
            else:
                stats[color,label,NAMES[int(i)]] = numbers[3:]
    return groups,stats


def candidates(pool,deck):
    if deck:
        colors = ''.join(c for n,c in BASICS.items() if pool.get(n))
        return [colors] if colors in PAIRS else []
    table = cards()
    # Avoid arbitrary pair choices on tied or colorless starts.
    scores = {color:sum(q for n,q in pool.items() if table[n]['color']!='C'
                        and eligible_card(table[n],set(color))) for color in PAIRS}
    best = max(scores.values())
    return [c for c,v in scores.items() if v==best] if best else []


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('games',type=Path,help='Pinned 17Lands TRK PremierDraftCombined game CSV.gz')
    save(aggregate(games(p.parse_args().games)),DATA)
