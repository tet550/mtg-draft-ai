"""TRK priors with optional color-specific 17Lands reviews."""
import csv
from trk_cards import ROOT
from trk_mechanics import PLANS

DATA = ROOT/'data/trk'
KINDS = {row[0]:row[1] for row in csv.reader(
    (DATA/'deck.tsv').read_text(encoding='utf8').splitlines(), delimiter='\t')}
LAND = {n for n,k in KINDS.items() if k=='land'}

POSTURES = ('pressure','balanced','attrition')
PATH = DATA/'type_values.tsv'
GUIDE = ('pressureは速攻、balancedは中速、attritionは消耗戦。個別事前値は0〜5。'
         '0は通常採用困難、2は穴埋め、3は標準、4は優先、5は最上位。'
         '戦略別の値はその戦略が機能する前提の置換値。未評価の組はそのタイプの基準行allを使う。'
         '戦略が機能しない場合は基準行も参照。最大値選択や合算、個別指標との二重加点はしない。'
         'reviewは17Landsの観測を参考にした置換値。選択済みのvalueに再加点しない。'
         '実際の構成と本文から補正理由を説明する。')


def load(path=PATH):
    table = {}
    with path.open(encoding='utf8') as stream:
        for row in csv.DictReader(stream, delimiter='\t'):
            name,key = row['name'],row['plan']
            values = {k:float(row[k]) for k in POSTURES}
            reason = row['reason'].strip()
            if (KINDS.get(name) not in ('creature','spell') or key in table.get(name,{})
                    or (key!='all' and (key not in PLANS or not reason))
                    or any(v*2 not in range(11) for v in values.values())):
                raise ValueError(f'Invalid TRK type value: {name} / {key}')
            table.setdefault(name,{})[key] = dict(values,reason=reason) if reason else values
    if {n for n,rows in table.items() if 'all' in rows} != {n for n,k in KINDS.items() if k!='land'}:
        raise ValueError('Incomplete TRK type values')
    return table


TABLE = load()


def matrix(names, color=None):
    result = {n:TABLE[n] for n in names if KINDS[n]!='land'}
    if color:
        from type_review import load
        for (c,k,n),review in load().items():
            if c==color and n in result:
                prior = TABLE[n][k]
                result[n] = dict(result[n])
                result[n][k] = dict(review,prior={p:prior[p] for p in POSTURES},color=c)
    return result


def selected(deck, posture, key, color=None):
    result = {}
    for n,rows in matrix(deck,color).items():
        source = key if key in rows else 'all'
        row = rows[source]
        result[n] = dict(copies=deck[n],value=row[posture],source=source)
        if source!='all':
            result[n].update(baseline=rows['all'][posture],reason=TABLE[n][source]['reason'])
        if 'prior' in row:
            result[n].update(prior=row['prior'][posture],
                             review={k:v for k,v in row.items() if k not in (*POSTURES,'prior')})
    return result
