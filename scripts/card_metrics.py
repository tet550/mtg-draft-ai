"""Optional card evidence and card-level correlations for TRK."""
import argparse
import csv
import json
from collections import defaultdict
from functools import lru_cache
from statistics import correlation, fmean, pvariance
from trk_cards import ROOT, CACHE, NAMES

DATA = ROOT/'data/trk'
PRIOR = ('grade','floor','base','ceiling','gross','board','hand','exchange','later')
OBSERVED = ('gih','oh','gd','iwd','alsa','ata')
GUIDE = ('card_reference はTRK非土地カード間の相対値。gradeは一次採用評価、floor/base/ceilingは二次評価の条件不足/標準/好条件の見積もり、grossは総価値、'
         'board/hand/exchange/laterは盤面・手札・交換・将来の事前推定。'
         'gih/oh/gdは手札・初手・途中ドロー時の勝率、iwdは手札と未ドローの勝率差。'
         'alsa/ataは最終目撃順・取得順で低いほど早い。実績には色や採用の偏りがある。'
         '参考標本不足は無視し、重複加点や勝率の直接推定はしない。')


def selection(text):
    keys = tuple(s.strip().lower() for s in text.split(','))
    if not set(keys)<=set(PRIOR+OBSERVED) or len(keys)!=len(set(keys)):
        raise argparse.ArgumentTypeError('Choose distinct metrics from '+','.join(PRIOR+OBSERVED))
    return keys


def positive(text):
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError('Minimum observations must be positive')
    return n


def options(parser):
    parser.add_argument('--card-metrics',type=selection,default=(),
                        help='Comma-separated subset of '+','.join(PRIOR+OBSERVED))
    parser.add_argument('--min-samples',type=positive,default=100)


def observed(row):
    oh, gd, unseen = row['oh'], row['gd'], row['gnd']
    wins = row['oh_wins']+row['gd_wins']
    def ratio(num,n):
        return (num/n if n else None,n)
    gih = ratio(wins,oh+gd)
    diff = gih[0]-row['gnd_wins']/unseen if unseen and oh+gd else None
    return dict(oh=ratio(row['oh_wins'],oh),gd=ratio(row['gd_wins'],gd),gih=gih,
                iwd=(diff,min(oh+gd,unseen)),ata=ratio(row['pick_sum'],row['taken']))


@lru_cache
def load(keys):
    out = {n:{} for n in NAMES}
    if set(keys)&set(PRIOR):
        from card_value import card
        for n in out:
            item = card(n)
            if set(keys)&{'floor','base','ceiling'}:
                from conditional import prior
                item.update(prior(n))
            out[n].update({k:(item[k],None) for k in keys if k in item})
    if 'alsa' in keys:
        with (DATA/'alsa.tsv').open(encoding='utf8') as f:
            for n,x,count,*_ in csv.reader(f,delimiter='\t'):
                out[n]['alsa'] = float(x),int(count)
    if set(keys)&(set(OBSERVED)-{'alsa'}):
        with (DATA/'card_stats.tsv').open(encoding='utf8') as f:
            for row in csv.DictReader(f,delimiter='\t'):
                n = row.pop('name')
                stats = observed({k:int(v) for k,v in row.items()})
                out[n].update({k:stats[k] for k in keys if k in stats})
    return out


def filtered(keys,minimum):
    return {n:{k:(x if count is None or count>=minimum else None,count)
               for k,(x,count) in fields.items()} for n,fields in load(keys).items()}


def nonlands():
    with (DATA/'deck.tsv').open(encoding='utf8') as f:
        return {n:int(cost) for n,kind,cost,*_ in csv.reader(f,delimiter='\t') if kind!='land'}


def attach(details,keys,minimum):
    if not keys:
        return details
    from relative import band
    data = filtered(keys,minimum)
    names = nonlands()
    stats = {}
    for k in keys:
        xs = [data[n][k][0] for n in names if data[n][k][0] is not None]
        if xs:
            stats[k] = len(xs),fmean(xs),pvariance(xs)
    result = dict(details)
    for n in names.keys() & details.keys():
        labels = {k:band(x,stats.get(k)) if x is not None else '参考標本不足'
                  for k,(x,_) in data[n].items()}
        result[n] = dict(details[n],card_reference=labels)
    return result


def compare(keys,minimum,group_by):
    data = filtered(keys,minimum)
    costs = nonlands()
    info = json.loads(CACHE.read_text(encoding='utf8')) if group_by in ('color','rarity') else {}
    groups = defaultdict(list)
    for n,cost in costs.items():
        label = 'all'
        if group_by=='color':
            label = ''.join(info[n]['colors']) or 'colorless'
        elif group_by=='rarity':
            label = info[n]['rarity']
        elif group_by=='mana':
            label = str(cost) if cost<6 else '6+'
        groups[label].append(n)
    result = []
    for label,names in sorted(groups.items()):
        for i,a in enumerate(keys):
            for b in keys[i+1:]:
                pairs = [(data[n][a][0],data[n][b][0]) for n in names
                         if data[n][a][0] is not None and data[n][b][0] is not None]
                r = None
                if len(pairs)>=3 and all(len(set(col))>1 for col in zip(*pairs)):
                    r = round(correlation(*zip(*pairs)),4)
                result.append(dict(group=label,a=a,b=b,cards=len(pairs),pearson=r))
    return result


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    options(p)
    p.add_argument('--group-by',choices=['all','rarity','color','mana'],default='all')
    p.add_argument('names',nargs='*',help='Exact card names for individual lookup')
    args = p.parse_args()
    keys = args.card_metrics or ('grade','gross','gih','iwd','alsa')
    if args.names:
        data = filtered(keys,args.min_samples)
        for name in args.names:
            if name not in data:
                p.error('Unknown card '+name)
        output = {n:{k:dict(value=round(x,6) if x is not None else None,n=count)
                     for k,(x,count) in data[n].items()} for n in args.names}
    else:
        if len(keys)<2:
            p.error('Choose at least two metrics to compare')
        output = compare(keys,args.min_samples,args.group_by)
    print(json.dumps(output,ensure_ascii=False,indent=2))
