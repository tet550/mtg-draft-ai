"""Build or inspect the TRK rule-based set prior. Observed pack supply is opt-in."""
import argparse
from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from itertools import combinations
from pathlib import Path
from math import comb
from statistics import fmean
import struct

from trk_cards import CACHE, ROOT, NAMES, check_rarities
from trk_deck import features
from trk_mechanics import PLANS, COMBOS, MARU, RULES, tags

VERSION = 'TRK-prior-v1'
PACKS = ROOT/'data/trk/packs.bin'
GUIDE = ('セット事前分析は本文からの仮説。sources は条件を支えるカード、payoffs は報酬側。'
         '枚数は重複し得る。色、支払い、順序、対象、競合を本文で再確認し、成立や勝利を断定しない。')


def catalog(details):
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


@lru_cache(maxsize=1)
def cards():
    return catalog(json.loads(CACHE.read_text(encoding='utf8')))


def counts(items):
    return dict(sorted(Counter(items).items()))


def stats(items):
    bodies = defaultdict(list)
    for c in items:
        if c['kind']=='creature':
            bodies[min(c['mv'],6)].append(c)
    sizes = {}
    for mv,group in sorted(bodies.items()):
        numeric = [c for c in group if c['power'].isdigit() and c['toughness'].isdigit()]
        if numeric:
            sizes[str(mv)] = dict(n=len(numeric),**{
                key:round(fmean(int(c[key]) for c in numeric),2) for key in ('power','toughness')})
    return dict(n=len(items),rarities=counts(c['rarity'] for c in items),
                kinds=counts(c['kind'] for c in items),
                curve=counts(str(min(c['mv'],6)) for c in items if c['kind']!='land'),
                bodies=sizes,roles=counts(t for c in items for t in c['tags']))


def supply(bank,table):
    """Draw 24 independent opening packs, retaining within-pack correlations."""
    if not bank or len(bank)%28:
        raise ValueError('Expected a nonempty TRK bank of 14-card packs')
    total = len(bank)//28
    copies,seen = Counter(),Counter()
    first,second = NAMES.index(MARU),NAMES.index(RULES)
    either = 0
    for pack in struct.iter_unpack('<14H',bank):
        if max(pack)>=len(NAMES):
            raise ValueError('Card ID outside the TRK catalog')
        copies.update(pack)
        seen.update(set(pack))
        either += first in pack or second in pack
    def absent(n):
        return (1-n/total)**24
    by_name = {n:dict(mean=round(24*copies[i]/total,5),p_any=round(1-absent(seen[i]),6))
               for i,n in enumerate(NAMES)}
    roles = Counter()
    for i,n in enumerate(NAMES):
        for tag in table[n]['tags']:
            roles[tag] += copies[i]
    plan_supply = {}
    for key,(_,colors,src,dst,_) in PLANS.items():
        # Show two-color availability only for strategies with a proposed pair.
        if len(colors)!=2 or not set(colors)<=set('WUBRG'):
            continue
        indices = [i for i,n in enumerate(NAMES) if eligible_card(table[n],set(colors))]
        def expected(role):
            return round(24*sum(copies[i] for i in indices if role in table[NAMES[i]]['tags'])/total,3)
        plan_supply[key] = dict(colors=colors,sources=expected(src),payoffs=expected(dst))
    return dict(source='17Lands TRK PremierDraft openings',packs=total,plan_supply=plan_supply,
                expected_per_pod={k:round(24*v/total,3) for k,v in roles.items()},
                maru_and_rules=round(1-absent(seen[first])-absent(seen[second])+absent(either),6),
                cards=by_name)


def partners(table):
    if 'risk' not in table[MARU]['tags']:
        raise ValueError('Expected TRK loss mode')
    return [dict(anchor=MARU,partner=n,action=k,condition=note)
            for k,note in COMBOS.items() for n,c in table.items() if k in c['tags']]


def distinct_probability(land_counts,draws,minimum):
    """Exact distinct names in the first draws of a 40-card deck, ignoring search."""
    ways = {(0,0):1}
    for copies in land_counts:
        nxt = Counter()
        for (taken,distinct),weight in ways.items():
            for n in range(min(copies,draws-taken)+1):
                nxt[taken+n,distinct+(n>0)] += weight*comb(copies,n)
        ways = nxt
    other = 40-sum(land_counts)
    return sum(w*comb(other,draws-t) for (t,d),w in ways.items() if d>=minimum)/comb(40,draws)


def eligible_card(item,pair):
    colors = set(item['color'])-{'C'}
    return item['kind']!='land' and (colors<=pair or (item['hybrid'] and bool(colors & pair)))


def color_pairs(table):
    """Count eligible nonlands. TRK hybrid symbols use the same pair throughout."""
    result = {}
    for first,second in combinations('WUBRG',2):
        pair = {first,second}
        eligible = [item for item in table.values() if eligible_card(item,pair)]
        result[first+second] = dict(stats(eligible),two_drops=sum(
            c['kind']=='creature' and c['mv']==2 for c in eligible))
    return result


def build(table):
    groups = defaultdict(list)
    for c in table.values():
        groups[c['color']].append(c)
    plans = {}
    for key,(label,colors,src,dst,caution) in PLANS.items():
        def members(role):
            return [n for n,c in table.items() if role in c['tags']]
        plans[key] = dict(label=label,colors=colors,source_tag=src,payoff_tag=dst,
                          sources=members(src),payoffs=members(dst),caution=caution)
    combos = partners(table)
    return dict(version=VERSION,guide=GUIDE,profile=stats(list(table.values())),
                colors={k:stats(v) for k,v in sorted(groups.items())},
                pairs=color_pairs(table),plans=plans,combos=combos,cards=table)


def context(pool, candidates=(), *, deck=False):
    """No estimated grade, pick data, simulated outcomes or opposing deck."""
    table = cards()
    owned = Counter(pool)
    if any(type(n)!=int or n<=0 for n in owned.values()) or (deck and owned.total()!=40):
        raise ValueError('Invalid counts or deck size')
    offered = set(candidates)
    names = set(owned)|offered
    unknown = names-table.keys()
    if unknown:
        raise ValueError(f'Unknown TRK cards: {sorted(unknown)}')
    roles = Counter()
    lands = []
    types = set()
    for n,v in owned.items():
        c = table[n]
        for tag in c['tags']:
            roles[tag] += v
        if c['kind']=='land':
            lands.append(n)
        if 'nonborg' in c['tags']:
            types.update(c['types'])
    active = {}
    for key,(label,_,src,dst,caution) in PLANS.items():
        offered_payoffs = sorted(n for n in offered if dst in table[n]['tags'])
        if not roles[dst] and not offered_payoffs:
            continue
        active[key] = dict(label=label,sources=roles[src],payoffs=roles[dst],caution=caution,
                           payoff_names=sorted(n for n in owned if dst in table[n]['tags']))
        if offered:
            active[key].update(offered_payoffs=offered_payoffs,
                               offered_sources=sorted(n for n in offered if src in table[n]['tags']))
    result = dict(version=VERSION,guide=GUIDE,plans=active)
    if 'worlds' in active:
        result['land_names'] = sorted(lands)
        result['land_note'] = '現在のリストのみ。後で加える基本土地や戦場到達率は含まない'
        if deck and 'The Destruction of Praxis' in names:
            result['praxis'] = dict(note='先手T6までの12枚で土地6種類を引く確率。色、加速、追加ドロー、サーチ、マリガンを無視',
                                    p_six=round(distinct_probability([owned[n] for n in lands],12,6),5))
    if 'federation' in active:
        result['nonborg_types'] = sorted(types)
    if 'station' in active:
        result['tap_triggers'] = roles['tap_reward']
    conditions = {}
    for name,tag in [('Anthropological Mission','noncreature'),('Support Mission','creature')]:
        if name in names:
            conditions[name] = dict(other_sources=roles[tag]-(owned[name] if tag=='noncreature' else 0),
                                    caution='設置後に残る誘発源を確認。生物トークンはこの枚数に含まない')
    if conditions:
        result['engines'] = conditions
    if MARU in names or RULES in names:
        matched = [dict(card=row['partner'],action=row['action'],owned=owned[row['partner']],
                        offered=row['partner'] in offered,condition=row['condition'])
                   for row in partners(table) if row['partner'] in names or row['partner']==RULES]
        result['maru'] = dict(anchor=MARU,owned=owned[MARU],offered=MARU in offered,
                              pair_owned=bool(owned[MARU] and owned[RULES]),
                              risk='4回目のアップキープに敗北する危険。通常の転送では戻せない。',
                              partners=matched)
    return result


def summary(report):
    lines = ['# TRK セット事前分析', '', report['guide'], '',
             'TRKとSDSのカードを種類ごとに1回数えます。色は構築候補の例です。各行の枚数は全色合計で、同じカードが複数の役割を持ちます。', '',
             '| 戦略候補 | 色 | 条件を支える種類 | 報酬側の種類 | 確認事項 |',
             '|---|---|---:|---:|---|']
    for plan in report['plans'].values():
        lines.append(f"| {plan['label']} | {plan['colors']} | {len(plan['sources'])} | {len(plan['payoffs'])} | {plan['caution']} |")
    lines += ['', '## 色ペア別の候補数', '',
              '色拘束を満たせる非土地の種類数です。無色と混成を含み、タッチは含みません。除去は本文の一部パターンに一致した候補です。', '',
              '| 色 | 非土地 | 生物 | 2マナ生物 | 除去候補 | モード選択 | 宇宙船 |',
              '|---|---:|---:|---:|---:|---:|---:|']
    for color,s in report['pairs'].items():
        r = s['roles']
        lines.append(f"| {color} | {s['n']} | {r.get('creature',0)} | {s['two_drops']} | {r.get('removal',0)} | {r.get('modal',0)} | {r.get('ship',0)} |")
    lines += ['', '## Kobayashi Maru Scenario', '',
              '| 相方 | 使い方 |','|---|---|']
    for row in report['combos']:
        lines.append(f"| {row['partner']} | {row['condition']} |")
    lines += ['', '## 各戦略の報酬側候補', '']
    for plan in report['plans'].values():
        lines.append('- **'+plan['label']+'**　'+' / '.join(plan['payoffs']))
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=ROOT/'runs/trk-prior')
    p.add_argument('--observed-packs',action='store_true')
    p.add_argument('--deck',action='store_true',help='Require a 40-card list with --pool')
    p.add_argument('--pool',type=Path,help='Partial or full list, count and English name per line')
    args = p.parse_args()
    if args.deck and not args.pool:
        p.error('--deck needs --pool')
    if args.pool:
        if args.observed_packs:
            p.error('Supply is only available for a set build')
        pool = Counter()
        for line in args.pool.read_text(encoding='utf8').splitlines():
            if line.strip() and line.strip()!='Deck':
                qty,name = line.strip().split(maxsplit=1)
                if int(qty)<=0:
                    p.error('Counts must be positive')
                pool[name] += int(qty)
        print(json.dumps(context(pool,deck=args.deck),ensure_ascii=False,indent=2))
    else:
        report = build(cards())
        report['input_sha256'] = sha256(CACHE.read_bytes()).hexdigest()
        args.output.mkdir(parents=True,exist_ok=True)
        def save(name,data):
            (args.output/name).write_text(json.dumps(data,ensure_ascii=False,indent=2,sort_keys=True)+'\n',encoding='utf8')
        save('prior.json',report)
        (args.output/'summary.md').write_text(summary(report),encoding='utf8')
        print(VERSION,report['profile']['kinds'],len(report['plans']),'plans',len(report['combos']),'links')
        if args.observed_packs:
            bank = PACKS.read_bytes()
            result = supply(bank,cards())
            result['input_sha256'] = sha256(bank).hexdigest()
            save('observed_supply.json',result)
            print('P(both in 24 packs)',result['maru_and_rules'])
