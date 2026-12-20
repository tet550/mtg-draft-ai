"""Type-specific and baseline TRK deck profiles. No wins or drafter metadata enter scoring."""
from pathlib import Path
import csv
import json

from math import comb
from statistics import fmean, pstdev

import early
from tempo import SCENARIOS, IDS
from trk_cards import ROOT

DATA = ROOT / 'data/trk'
ALSA = {n:float(a) for n,a,*_ in csv.reader((DATA/'alsa.tsv').read_text(encoding="utf8").splitlines(), delimiter='\t')}
LAND = {n for n,k,*_ in csv.reader((DATA/'deck.tsv').read_text(encoding="utf8").splitlines(), delimiter='\t') if k=='land'}
with (DATA/'roles.tsv').open(encoding='utf8') as f:
    ROLES = {row['name']:tuple(float(row[k]) for k in ('extra','engine','discard','answer','delay'))
             for row in csv.DictReader(f, delimiter='\t')}

# Axis order: development, attack, defense, resources, interaction, early_response.
WEIGHTS = {
    'balanced': (20, 15, 15, 25, 25, 0),
    'balanced_early': (15, 15, 15, 25, 20, 10),
    'pressure': (30, 30, 5, 10, 25, 0),
    'attrition': (10, 5, 25, 35, 25, 0),
}
GROUPS = {
    'development': ('mana_spent','multi_spell','power_t3'),
    'attack': ('attack_mean',),
    'defense': ('defend_mean',),
    'resources': ('resource_units',),
    'interaction': ('interaction_units',),
    'early_response': ('early_index',),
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
    rates = early.probabilities(deck)
    v.update({key:fmean(side[key] for side in rates.values()) for key in early.LABELS})
    v['early_index'] = (v['t2_response'] + v['t2_then_t3_response']) / 2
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


def check_weights(weights, *, legacy=False):
    allowed = [set(GROUPS)]
    if legacy:
        allowed.append(set(GROUPS)-{'early_response'})
    if not isinstance(weights, dict) or set(weights) not in allowed:
        raise ValueError('Expected six axes including early_response')
    if any(type(w) is not int or not 5 <= w <= 40 for w in weights.values()):
        raise ValueError('Each axis weight must be an integer from 5 to 40')
    if sum(weights.values()) != 100:
        raise ValueError('Axis weights must sum to 100')
    return {key: weights[key] for key in GROUPS if key in weights}


def weighted(axes, weights):
    weights = check_weights(weights, legacy=True)
    parts = {k: axes[k] * w / 100 for k, w in weights.items()}
    return dict(overall=round(sum(parts.values()), 2),
                contributions={k: round(v, 4) for k, v in parts.items()})


def main():
    import argparse
    import sys
    from judge import parse_deck, evidence
    from pick import complete
    from trk_cards import CACHE
    from tempo import simulate
    import strategy

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, help='One classification or a paired JSON with --side')
    parser.add_argument('--side', choices=['A','B'])
    parser.add_argument('--endpoint')
    parser.add_argument('--model')
    parser.add_argument('--request', action='store_true', help='Print blind classification input only')
    args = parser.parse_args()
    if bool(args.endpoint) != bool(args.model) or (args.side and not args.plan):
        parser.error('Use --endpoint with --model and --side with --plan')
    if sum(map(bool, (args.plan, args.endpoint, args.request))) > 1:
        parser.error('Choose only one of --plan, --endpoint or --request')
    try:
        deck = parse_deck(sys.stdin.read())
        if args.plan or args.endpoint or args.request:
            details = json.loads(CACHE.read_text(encoding='utf8'))
            state = evidence(deck, deck, details, 42, 10000)
            side = state['A']
            data = strategy.request(state, 'A', full=True)
            if args.request:
                print(json.dumps(dict(system=strategy.CLASSIFY, input=data), ensure_ascii=False, indent=2))
                return
            if args.plan:
                plan = json.loads(args.plan.read_text(encoding='utf8'))
                if args.side:
                    plan = plan[args.side]
            else:
                plan = complete(args.endpoint, args.model, data, system=strategy.CLASSIFY)
        stats = simulate([sorted(IDS[n] for n in deck.elements())],42,10000,combat=True)[0]
        result = evaluate(deck, stats)
        result['early_rates'] = early.probabilities(deck)
        if args.plan or args.endpoint:
            side.update(tempo=stats, axes={k: result[k] for k in GROUPS})
            selected = strategy.select(side, plan, legacy=bool(args.plan))
            result['fixed_overall'] = result.pop('overall')
            result.update(strategy=selected['strategy'], **weighted(side['axes'], plan['weights']))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, OSError, IndexError) as exc:
        sys.exit(f'Rating failed: {exc}')


if __name__ == '__main__':
    main()
