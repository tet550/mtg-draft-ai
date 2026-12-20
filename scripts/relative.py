"""Expose descriptive bands only, never numerical deck scores, to the comparison judge."""
import csv
from functools import lru_cache
from math import sqrt

from early import BASICS
from trk_cards import ROOT

MIN_GROUP = 30


@lru_cache(maxsize=1)
def distribution():
    with (ROOT/'data/trk/distribution.tsv').open(encoding='utf8') as stream:
        return {(r['group'],r['metric'],r['side']):
                (int(r['n']),float(r['mean']),float(r['variance']))
                for r in csv.DictReader(stream, delimiter='\t')}


def band(value, stats):
    if value is None:
        return '未測定'
    if not stats or stats[0] < MIN_GROUP:
        return '参考標本不足'
    _, mean, variance = stats
    if variance == 0:
        return '基準内に差なし' if abs(value-mean)<1e-9 else '基準内に差なし・比較対象外'
    z = (value - mean) / sqrt(variance)
    if abs(z) < .5:
        return '平均付近'
    if z > 0:
        return 'かなり高め' if z >= 1.5 else '高め'
    return 'かなり低め' if z <= -1.5 else '低め'


def context(deck, key, value):
    group = ''.join(c for land,c in BASICS.items() if deck.get(land,0))
    groups = {'TRK全体':'all'}
    if len(group) == 2:
        groups['同じ色ペア '+group] = group
    values = value if isinstance(value,dict) else {'both':value}
    table = distribution()
    return {label:{side:band(x,table.get((code,key,side))) for side,x in values.items()}
            for label,code in groups.items()}


def comparison_input(selected):
    # Explicit allowlist prevents score/weight diagnostics from crossing the model boundary.
    result = {k:selected[k] for k in ('format','scope','cards','only_A','only_B')}
    for label in 'AB':
        side = selected[label]
        plan = {k:side['strategy'][k] for k in ('type','plan','limit','cards','primary','risk')}
        metrics = {key:dict(definition=m['definition'],
                            relative=context(side['list'],key,m['value']))
                   for key,m in side['metrics'].items()}
        result[label] = dict(list=side['list'], strategy=plan, metrics=metrics)
    return result
