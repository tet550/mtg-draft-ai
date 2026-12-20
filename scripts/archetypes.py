"""Optional empirical color, strategy and role evidence for TRK."""
import argparse
from collections import Counter, defaultdict
import csv
from functools import lru_cache
from itertools import combinations
import json
from pathlib import Path

from set_analysis import cards, eligible_card
from trk_cards import NAMES, ROOT
from trk_mechanics import PLANS

DATA = ROOT/'data/trk/archetypes.tsv'
PAIRS = tuple(a+b for a,b in combinations('WUBRG',2))
# Historical cohort definitions only. Never choose a grade from a threshold.
LIMITS = dict(station=(10,3),borg=(6,2),dilemma=(5,2),sacrifice=(3,2),
              landfall=(2,3),counters=(4,2),spells=(9,2),graveyard=(3,1),
              power8=(5,2),worlds=(6,1),beam=(4,2),federation=(6,1),tokens=(4,1))
BASICS = dict(zip(('Plains','Island','Swamp','Mountain','Forest'),'WUBRG'))
GUIDE = ('色ペアと戦略の勝率は17Lands純正2色の観測値。複数戦略への重複所属あり。'
         '母数不足はnull。勝率は参考に限り、強い色の全カードを一律加点しない。'
         'cohort=falseやpossible_reviewsは未確定の進路。prior_reviewは以前の判断で、現在の採否は再考する。'
         'sourceは条件を支える側、payoffは報酬側。色の合う取得済みカードの不足役割と競合を確認。'
         'GIHは手札に来た延べ枚数での勝率、IWDは未ドローとの差。対象自身も戦略分類に含む。'
         '因果効果や成立確率と解釈しない。補正理由には関連する色・戦略、カードの役割と制約を記す。')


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


def games(path):
    from build_card_stats import rows, GAMES
    it = rows(path,GAMES)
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


def group_stats(color,label,minimum):
    d,n,w = load()[0].get((color,label),(0,0,0))
    return dict(drafts=d,games=n,wr_pct=round(100*w/n,2) if n>=minimum else None)


def card_stats(color,label,name,minimum):
    g,w,u,v = load()[1].get((color,label,name),(0,0,0,0))
    return dict(gih_n=g,gnd_n=u,gih_pct=round(100*w/g,2) if g>=minimum else None,
                iwd_pp=round(100*(w/g-v/u),2) if min(g,u)>=minimum else None)


def role_card(color,label,name,minimum=100):
    """Compare the same card inside and outside this cohort within the color."""
    from conditional import prior
    color = pair(color)
    if name not in cards() or not eligible_card(cards()[name],set(color)):
        raise ValueError(f'Expected a nonland playable in {color}: {name}')
    roles = index().get(name,{}).get(label)
    if not roles:
        raise ValueError(f'No role for {name} in {label}')
    current = card_stats(color,label,name,minimum)
    all_color = card_stats(color,'all',name,minimum)
    raw = load()[1]
    outside = [a-b for a,b in zip(raw.get((color,'all',name),(0,)*4),
                                  raw.get((color,label,name),(0,)*4))]
    n,w,u,v = outside
    return dict(color=color,plan=label,label=PLANS[label][0],card=name,roles=roles,
                base=prior(name)['base'],color_group=group_stats(color,'all',minimum),
                plan_group=group_stats(color,label,minimum),card_in_color=all_color,
                card_in_plan=current,card_outside_plan=dict(gih_n=n,gnd_n=u,
                gih_pct=round(100*w/n,2) if n>=minimum else None,
                iwd_pp=round(100*(w/n-v/u),2) if min(n,u)>=minimum else None))


def validated_feedback(items,minimum):
    if not isinstance(items,list):
        raise ValueError('Expected a JSON array of role adjustments')
    out = {}
    for row in items:
        if not isinstance(row,dict) or set(row)!={'color','plan','card','direction','reason'} or not all(
                isinstance(x,str) and x.strip() for x in row.values()):
            raise ValueError('Expected color, plan, card, direction, reason')
        key = pair(row['color']),row['plan'],row['card']
        if key in out or row['direction'] not in ('up','down','hold'):
            raise ValueError('Duplicate or invalid adjustment')
        ref = role_card(*key,minimum)
        if ref['card_in_plan']['iwd_pp'] is None and row['direction']!='hold':
            raise ValueError(f'Insufficient observations for {key}. Use hold.')
        out[key] = dict(direction=row['direction'],reason=row['reason'])
    return out


def reading(path,minimum):
    if path is None:
        return {}
    # Keep a stricter user cutoff from applying a previously accepted sparse review.
    items = json.loads(path.read_text(encoding='utf8'))
    reviews = validated_feedback(items,1)
    return {k:v for k,v in reviews.items() if v['direction']=='hold'
            or card_stats(*k,minimum)['iwd_pp'] is not None}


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


def evidence(pool,pack=(),*,deck=False,minimum=100,feedback=None):
    table = cards()
    roles = index()
    feedback = feedback or {}
    focus = set(pool) if deck else set(pack)
    pairs = candidates(pool,deck)
    out = dict(guide=GUIDE,minimum=minimum,colors={},contexts=[])
    if not deck:
        out['colors'] = {c:group_stats(c,'all',minimum) for c in PAIRS}
    for color in pairs:
        if deck:
            out['colors'][color] = group_stats(color,'all',minimum)
        playable = {n:q for n,q in pool.items() if eligible_card(table[n],set(color))
                    or (table[n]['kind']=='land' and (deck or n not in BASICS or BASICS[n] in color))}
        counts = profile(playable)
        active = matches(counts)
        options = sorted(n for n in focus if n in playable or eligible_card(table[n],set(color)))
        choices = []
        for k,(label,_,_,_,_) in PLANS.items():
            role_names = [n for n in options if k in roles[n]]
            if not role_names:
                continue
            source,payoff = counts[k]['source'],counts[k]['payoff']
            offered_reward = any('payoff' in roles[n][k] for n in role_names)
            if (deck and k not in active) or (not payoff and not offered_reward):
                continue
            row = dict(color=color,plan=k,label=label,cohort=k in active,
                       sources=source,payoffs=payoff,source_min=LIMITS[k][0],payoff_min=LIMITS[k][1],
                       group=group_stats(color,k,minimum),cards={})
            for name in role_names:
                entry = dict(roles=roles[name][k])
                if table[name]['kind']!='land':
                    metrics = card_stats(color,k,name,minimum)
                    if row['group']['wr_pct'] is not None and metrics['gih_pct'] is not None:
                        entry.update(metrics)
                        entry['same_color_gih_pct'] = card_stats(color,'all',name,minimum)['gih_pct']
                    if (color,k,name) in feedback:
                        entry['prior_review'] = feedback[color,k,name]
                row['cards'][name] = entry
            priority = (any('prior_review' in v for v in row['cards'].values()),k in active,
                        payoff,offered_reward,source)
            choices.append((priority,row))
        # Limit token volume. Ordering never uses the win rate.
        out['contexts'].extend(r for _,r in sorted(choices,key=lambda x:x[0],reverse=True)[:3])
    if not deck:
        out['candidate_roles'] = {n:roles[n] for n in sorted(focus)}
        if not pairs and feedback:
            out['possible_reviews'] = [dict(color=c,plan=k,card=n,**v)
                                       for (c,k,n),v in feedback.items() if n in focus]
    if not pairs and deck:
        out['note'] = '基本土地から2色を特定できないため、色別実績は保留'
    return out


def options(parser):
    parser.add_argument('--archetypes',action='store_true',help='Include color/plan evidence and LLM adjustments')
    parser.add_argument('--role-feedback',type=Path,help='Reviewed color/plan/card adjustments (implies --archetypes)')


def summary(minimum=100):
    def pct(row):
        return '—' if row['wr_pct'] is None else f"{row['wr_pct']:.2f}%"
    lines = ['# TRK 色ペアと戦略別の実績','',
             '17Lands PremierDraft、タッチなしの2色40枚。戦略は重複可。勝率は試合数で集計し、'
             f'{minimum}試合未満は伏せます。勝率差は同色全体を含む記述統計で、採用の因果効果は示しません。','',
             '| 色 | 試合 | 勝率 |','|---|---:|---:|']
    for color in PAIRS:
        base = group_stats(color,'all',minimum)
        lines.append(f"| {color} | {base['games']} | {pct(base)} |")
    for k,(label,_,src,dst,_) in PLANS.items():
        lines.extend(['',f'## {label} ({k})','',
                      f'供給側 `{src}` が {LIMITS[k][0]} 以上、報酬側 `{dst}` が {LIMITS[k][1]} 以上。','',
                      '| 色 | ドラフト | 試合 | 戦略内勝率 | 同色全体との差 (pt) |','|---|---:|---:|---:|---:|'])
        for c in PAIRS:
            row = group_stats(c,k,minimum)
            base = group_stats(c,'all',minimum)
            diff = '—' if row['wr_pct'] is None else f"{row['wr_pct']-base['wr_pct']:+.2f}"
            lines.append(f"| {c} | {row['drafts']} | {row['games']} | {pct(row)} | {diff} |")
    return '\n'.join(lines)


def main():
    from card_metrics import positive
    from trk_cards import CACHE
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--build',type=Path,help='Pinned TRK game snapshot')
    p.add_argument('--color',type=pair,choices=PAIRS)
    p.add_argument('--plan',choices=PLANS)
    p.add_argument('--card',action='append',default=[])
    p.add_argument('--min-samples',type=positive,default=100)
    p.add_argument('--validate',type=Path)
    p.add_argument('--summary',action='store_true')
    args = p.parse_args()
    m = args.min_samples
    if args.build:
        save(aggregate(games(args.build)),DATA)
    if args.summary:
        print(summary(args.min_samples))
        return
    if args.validate:
        print('Validated',len(validated_feedback(json.loads(args.validate.read_text(encoding='utf8')),m)),'role reviews')
        return
    if args.card:
        if not args.color or not args.plan:
            p.error('Use --color and --plan with --card')
        details = json.loads(CACHE.read_text(encoding='utf8'))
        entries = [role_card(args.color,args.plan,n,m) for n in args.card]
        result = dict(guide=GUIDE,task='各カードについてcolor,plan,card,direction(up/down/hold),reasonを持つJSON配列を返す。戦略内IWDがnullならhold。'
                      '事前評価baseを基準に、カード本文・同色の他構築との差・弱点から補正理由を説明する。',
                      cards={n:details[n] for n in args.card},evidence=entries)
    else:
        result = {c:{k:group_stats(c,k,m) for k in ['all',*( [args.plan] if args.plan else PLANS)]}
                  for c in ([args.color] if args.color else PAIRS)}
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
