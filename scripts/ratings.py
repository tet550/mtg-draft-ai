"""Fixed TRK deck profiles. No wins or drafter metadata enter scoring."""
import csv
import json

from math import comb
from statistics import fmean, pstdev

from tempo import SCENARIOS, IDS
from trk_cards import ROOT

DATA = ROOT / 'data/trk'
ALSA = {n:float(a) for n,a,*_ in csv.reader((DATA/'alsa.tsv').read_text(encoding="utf8").splitlines(), delimiter='\t')}
LAND = {n for n,k,*_ in csv.reader((DATA/'deck.tsv').read_text(encoding="utf8").splitlines(), delimiter='\t') if k=='land'}
with (DATA/'roles.tsv').open(encoding='utf8') as f:
    ROLES = {row['name']:tuple(float(row[k]) for k in ('extra','engine','discard','answer','delay'))
             for row in csv.DictReader(f, delimiter='\t')}

# Axis order: development, attack, defense, resources, interaction.
WEIGHTS = {
    'balanced': (20, 15, 15, 25, 25),
    'pressure': (30, 30, 5, 10, 25),
    'attrition': (10, 5, 25, 35, 25),
}
GROUPS = {
    'development': ('mana_spent','multi_spell','power_t3'),
    'attack': ('attack_mean',),
    'defense': ('defend_mean',),
    'resources': ('resource_units',),
    'interaction': ('interaction_units',),
}


def roles(deck):
    sums = [0.0]*5
    for name,n in deck.items():
        for i, value in enumerate(ROLES.get(name, ())):
            sums[i] += n*value
    # These searches depend on actual deck contents. Automatons search once
    # for remaining copies. Estimate the library fraction after seeing ten.
    copies = deck.get('Andromedan Automatons', 0)
    sums[0] += max(0,copies-1)*30/39
    artifacts = sum(n for name,n in deck.items() if name in ARTIFACTS)
    sums[0] += deck.get('Rutherford, Upgraded Ensign',0)*(1-comb(max(0,39-artifacts),6)/comb(39,6))
    return dict(zip(('extra','engine','discard','answer','delay'),sums))


ARTIFACTS = frozenset((DATA/'artifacts.txt').read_text(encoding='utf8').splitlines())


def features(deck, simulation):
    v = roles(deck)
    nonlands = [n for n in deck.elements() if n not in LAND]
    v['quality'] = -fmean(ALSA[n] for n in nonlands)
    v['resource_units'] = v['extra']+v['engine']+v['discard']
    v['interaction_units'] = v['answer']+.5*v['delay']
    for name in GROUPS['development']:
        v[name] = fmean(simulation[s][name] for s in ('play','draw'))
    for axis in ('attack','defend'):
        v[axis+'_mean'] = fmean(simulation[s][axis+'_'+b] for s in ('play','draw') for b in SCENARIOS)
    return v


def reference(values):
    keys = ['quality']+[k for fields in GROUPS.values() for k in fields]
    return {key: [fmean(v[key] for v in values),pstdev(v[key] for v in values)] for key in keys}


def score(values, ref):
    def points(k):
        mean,sd = ref[k]
        return max(0,min(100,50+15*(values[k]-mean)/sd)) if sd else 50
    axes = {name:fmean(points(k) for k in fields) for name,fields in GROUPS.items()}
    profiles = {name:sum(w*x for w,x in zip(weights,axes.values(),strict=True))/100
                for name,weights in WEIGHTS.items()}
    quality = points('quality')
    return dict(**axes,**profiles,alsa=quality,overall=.4*quality+.6*profiles['balanced'])


def evaluate(deck, simulation):
    values = features(deck,simulation)
    ref = json.loads((DATA/'reference.json').read_text(encoding='utf8'))
    return {k:round(v,2) for k,v in score(values,ref).items()}


if __name__ == '__main__':
    import sys
    from tempo import simulate
    from judge import parse_deck
    deck = parse_deck(sys.stdin.read())
    stats = simulate([sorted(IDS[n] for n in deck.elements())],42,10000,combat=True)[0]
    print(json.dumps(evaluate(deck,stats),indent=2))
