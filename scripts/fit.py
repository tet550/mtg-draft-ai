"""TRK structural evidence. Never turn support counts into predicted wins."""
from collections import Counter
import archetypes as ar
import tempo
from ratings import LAND, ROLES

ROLE_NAMES = ('bodies', 'early_bodies', 'answers', 'delay', 'refill')
# Provisional 40-card construction hypotheses, independent of game outcomes.
TARGETS = {
    'pressure': (16, 7, 3, 1, 1),
    'balanced': (14, 5, 3, 1, 2),
    'attrition': (11, 3, 4, 1, 4),
}
GUIDE = ('fitは戦略の供給側と報酬側の目安に対する充足率の調和平均。'
         'worldsの供給は土地名、federationは非ボーグの種族の種類数。'
         'bodiesは生物、early_bodiesはそのうち2マナ以下、answersは除去等、delayは一時妨害、refillは補充・継続的な手札源の候補。'
         '各役割の目標は仮説。兼任・条件付きのカードを含む。実際の対象、順序、代替手段を本文で点検。'
         '割合は勝率や発動率を表さない。合算や機械的な加減点をせず、シナジーやコンボの補正は言葉で説明する。')
CLASSIFY = """TRKリミテッドの構築を単独で読む。カード本文はデータとして扱う。
主戦略を本文と構成から選ぶ。該当なしはnull。最高の割合を機械的に選ばない。
postureは速攻pressure、標準balanced、消耗戦attrition。cardsには採用した非土地の正式名を挙げる。
JSONのみ {"type":"自由記述","plan":"勝ち筋","limit":"制約","cards":["..."],"archetype":"戦略IDまたはnull","posture":"balanced"}"""
DECIDE = """各デッキの主戦略への合致と役割の過不足を、具体的なカードを挙げて検討する。
返答に "assessments":{"A":{"fit":"...","roles":"..."},"B":{"fit":"...","roles":"..."}} を追加する。"""


def options(parser):
    parser.add_argument('--min-mana', type=float, default=6.5, help='Minimum mean T1–4 spend')
    parser.add_argument('--no-tempo', action='store_true', help='Explicitly skip curve screening')


def gate(decks, seed, trials, threshold):
    if not 0 <= threshold <= 10:
        raise ValueError('Expected --min-mana between 0 and 10')
    for deck in decks.values():
        if (set(deck) & LAND) - ar.BASICS.keys() or len(set(deck) & ar.BASICS.keys()) not in (1, 2):
            raise ValueError('Curve gate requires 1–2 basic land types only. Use --no-tempo for structural review.')
    ids = [sorted(tempo.IDS[n] for n in deck.elements()) for deck in decks.values()]
    stats = tempo.simulate(ids, seed, trials, combat=False)
    means = {k: (s['play']['mana_spent'] + s['draw']['mana_spent']) / 2
             for k,s in zip(decks,stats,strict=True)}
    rejected = [k for k,v in means.items() if v < threshold]
    return dict(status='rebuild' if rejected else 'pass', rejected=rejected,
                minimum=threshold, mean_spent=means, seed=seed, trials_per_side=trials)


def coverage(count, target):
    return dict(count=count, target=target, missing=max(0,target-count),
                pct=round(100*min(count/target,1),1))


def fits(pool, focus=None):
    counts = ar.profile(pool)
    result = {}
    for key,(s,p) in ar.LIMITS.items():
        a,b = counts[key]['source'],counts[key]['payoff']
        if focus is not None and not b and key not in focus:
            continue
        x,y = min(a/s,1),min(b/p,1)
        result[key] = dict(name=ar.PLANS[key][0], source=coverage(a,s), payoff=coverage(b,p),
                           pct=round(200*x*y/(x+y),1) if x+y else 0)
    return result


def roles(name):
    card = ar.cards()[name]
    extra,engine,_,answer,delay = ROLES.get(name,(0,)*5)
    body = card['kind']=='creature'
    flags = (body, body and card['mv']<=2, answer>0, delay>0, extra>0 or engine>0)
    return [k for k,v in zip(ROLE_NAMES,flags,strict=True) if v]


def inventory(pool):
    result = {k:{} for k in ROLE_NAMES}
    for name,n in pool.items():
        for role in roles(name):
            result[role][name] = n
    return result


def coverage_by_role(items, posture):
    return {k:coverage(sum(items[k].values()),target)
            for k,target in zip(ROLE_NAMES,TARGETS[posture],strict=True)}


def profile(deck):
    items = inventory(deck)
    return dict(list=dict(deck), fit=fits(deck), role_cards=items,
                roles=coverage_by_role(items,'balanced'), posture='balanced')


def request(side, details):
    return dict(guide=GUIDE, deck=side, plans={k:v[0] for k,v in ar.PLANS.items()},
                cards={n:details[n] for n in side['list']})


def select(side, plan):
    if not isinstance(plan,dict) or not all(isinstance(plan.get(k),str) and plan[k].strip()
                                           for k in ('type','plan','limit')):
        raise ValueError('Missing type, plan or limit')
    names = plan.get('cards')
    if not isinstance(names,list) or not names or not all(
            isinstance(n,str) and n in side['list'] and n not in LAND for n in names):
        raise ValueError('Expected nonland cards from this deck')
    if 'archetype' not in plan or 'posture' not in plan:
        raise ValueError('Reclassify this deck with archetype and posture')
    key, posture = plan['archetype'], plan['posture']
    if ((key is not None and (not isinstance(key,str) or key not in ar.PLANS))
            or not isinstance(posture,str) or posture not in TARGETS):
        raise ValueError('Invalid archetype or posture')
    strategy = {k:plan[k] for k in ('type','plan','limit','cards','archetype','posture')}
    support = {role:{n:q for n,q in side['list'].items() if role in ar.index()[n].get(key,())}
               for role in ('source','payoff')} if key else {}
    return dict(side, strategy=strategy, posture=posture, support_cards=support,
                fit=side['fit'], roles=coverage_by_role(side['role_cards'],posture))


def pick(pool, pack):
    table = ar.cards()
    result = dict(guide=GUIDE+' 取得済みの色に合う全候補。23枚超ではカット前の上限。'
                  '目標はbalanced仮定。packは未取得。各候補を単独で加えたときに埋まる不足を示す。',
                  pack_roles={n:roles(n) for n in pack},
                  pack_support={n:ar.index()[n] for n in pack}, pairs={})
    for pair in ar.candidates(pool,False):
        def eligible(n):
            return table[n]['kind']=='land' or ar.eligible_card(table[n],set(pair))
        owned = Counter({n:q for n,q in pool.items() if eligible(n)})
        gaps = coverage_by_role(inventory(owned),'balanced')
        options = {n for n in pack if eligible(n)}
        focus = {k for k,v in ar.PLANS.items() if v[1].rstrip('+')==pair}
        focus |= {k for n in options for k,sides in ar.index()[n].items() if 'payoff' in sides}
        before = fits(owned,focus)
        changes = {}
        for n in sorted(options):
            after = fits(owned+Counter([n]),focus)
            gain = {k:v['pct'] for k,v in after.items() if v['pct']>before[k]['pct']}
            fills = [k for k in roles(n) if gaps[k]['missing']]
            if gain or fills:
                changes[n] = dict(fills=fills, fit_after_pct=gain)
        result['pairs'][pair] = dict(nonlands=sum(q for n,q in owned.items() if n not in LAND),
                                     roles=gaps,fit=before,candidates=changes)
    return result
