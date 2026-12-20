"""TRK-v2 conditional grades. Only rules text and the supplied list enter scoring."""
import argparse
from collections import Counter
import csv
from functools import lru_cache
import json
import re

from card_value import DATA, KINDS, TABLE, ARTIFACTS
from set_analysis import cards, partners, CACHE, MARU, RULES

VERSION = 'TRK-v2'
LABELS = dict(
    land_names='異なる土地名の数。実際に並ぶ時期と色を確認',
    ship_support='正のパワーの生物数から追加の宇宙船数を減算。タップ競合に注意',
    artifact_body='アーティファクト生物とその生成源', modal='モード選択源',
    fodder='生け贄候補の生成源。対象制限を確認', extra_land='追加の土地を出す手段',
    counter_source='+1/+1カウンター供給源', noncreature='非生物呪文。設置後に使える枚数を確認',
    leave_grave='墓地を離れる手段', pressure='印刷パワー3以上の生物',
    etb_body='戦場に出た時の能力を持つ生物', types='ボーグ以外の生物の種族数',
    token='トークン生成源。置換による用途の変化も確認', creature='生物カード数',
    copies='他の同名カード', maru='0 回避なし、1 回避候補あり、2 譲渡役あり',
    rules='コバヤシマルとの組。譲渡のタイミングを確認',
    mountain_curve='0 基本山なし、1 山あり、2 山3枚以上かつ2マナ以下の生物6枚以上',
    ramp='マナ加速候補', artifact='アーティファクト呪文', draw='追加ドロー源',
    ships='宇宙船の枚数')
LEVELS = ('floor','base','ceiling')


def load():
    result = {}
    with (DATA/'prior/conditional.tsv').open(encoding='utf8') as stream:
        for row in csv.DictReader(stream,delimiter='\t'):
            name = row['name']
            lo,hi = int(row['standard']),int(row['strong'])
            a,b,c = [float(row[k]) for k in LEVELS]
            if (name in result or KINDS.get(name) not in ('spell','creature')
                    or row['condition'] not in LABELS or not 0 < lo <= hi
                    or not 0 <= a <= b <= c <= 5):
                raise ValueError(f'Invalid conditional prior: {name}')
            result[name] = dict(condition=row['condition'],standard=lo,strong=hi,
                                floor=a,base=b,ceiling=c)
    return result


RULE = load()


def prior(name):
    grade = TABLE[name]['grade']
    return dict(original=grade,**RULE.get(name,dict.fromkeys(LEVELS,grade)))


@lru_cache(maxsize=1)
def support_tags():
    details = json.loads(CACHE.read_text(encoding='utf8'))
    table = cards()
    result = {}
    for n,c in table.items():
        t = set(c['tags'])
        text = re.sub(r'\([^()]*\)','',details[n].get('text','')).lower()
        if n in ARTIFACTS and c['kind']!='land':
            t.add('artifact')
        if c['kind']=='creature' and c['mv']<=2:
            t.add('cheap')
        if re.search(r'\bdraw (?:a|two|three|x) cards?\b',text) and 'opponent draws' not in text:
            t.add('draw')
        if n in {'Final Frontier','Genesis Device','Xenobotanist','Savvy Profiteer',
                 'Jadzia Dax, Living Legacy','Class-F Shuttlecraft','David and Carol Marcus, Creators',
                 'Rishkar, Peema Renegade','The Naked Time','Hit It!','Stable Wormhole',
                 'U.S.S. Voyager, Lone Wanderer'}:
            t.add('ramp')
        result[n] = t
    return result


class Support:
    def __init__(self, pool, *, deck=False):
        if (deck and sum(pool.values())!=40) or any(
                n not in TABLE or type(q)!=int or q<=0 for n,q in pool.items()):
            raise ValueError('Check TRK names and quantities. A deck requires 40 cards.')
        self.deck = deck
        self.pool = Counter(pool)
        self.counts = Counter()
        self.types = Counter()
        table = cards()
        tags = support_tags()
        for name,count in pool.items():
            for t in tags[name]:
                self.counts[t] += count
            if 'land' in tags[name]:
                self.counts['land_names'] += 1
            if 'nonborg' in tags[name]:
                for t in table[name]['types']:
                    self.types[t] += count

    def value(self, name, key, offered=False):
        """Exclude the card being rated. Pack alternatives never support each other."""
        tags = support_tags()[name]
        def other(t):
            return self.counts[t] - int(not offered and t in tags)
        if key=='maru':
            if self.pool[RULES]:
                return 2
            return int(any(self.pool[p['partner']] for p in partners(cards())))
        if key=='rules':
            return int(bool(self.pool[MARU]))
        if key=='copies':
            return self.pool[name]-int(not offered)
        if key=='mountain_curve':
            return int(self.pool['Mountain']>0)+int(self.pool['Mountain']>=3 and other('cheap')>=6)
        if key=='ship_support':
            return max(0,other('crew')-other('ship'))
        if key=='ships':
            return other('ship')
        if key=='types':
            own = cards()[name]['types'] if 'nonborg' in tags and not offered else []
            return sum(q>int(t in own) for t,q in self.types.items())
        return other(key)

    def level(self,name,offered=False):
        if name not in RULE:
            return 'base'
        if not offered and not self.pool[name]:
            raise ValueError(f'{name} is not in this list')
        rule = RULE[name]
        v = self.value(name,rule['condition'],offered)
        if v>=rule['strong']:
            return 'ceiling'
        if v>=rule['standard'] or not self.deck:
            return 'base'
        return 'floor'

    def report(self,name,offered=False):
        data = prior(name)
        level = self.level(name,offered)
        if name in RULE:
            key = data['condition']
            data.update(support=self.value(name,key,offered),reason=LABELS[key])
        return dict(data,level=level,grade=data[level])


def evidence(pool,pack=(),*,deck=False):
    """Only qualitative shifts go to the LLM, never numeric grades."""
    support = Support(pool,deck=deck)
    def describe(name,offered):
        row = support.report(name,offered)
        label = ('かなり低め','低め','標準','高め','かなり高め')
        def band(x):
            return label[sum(x>=bound for bound in (1.5,2.5,3.5,4.5))]
        return dict(condition=row['reason'],support=row['support'],
                    adoption=band(row['grade']),potential=band(row['ceiling']),
                    assessment={'floor':'条件不足','base':'標準' if deck else '未確定',
                                'ceiling':'好条件候補'}[row['level']])
    return dict(version=VERSION,guide='adoptionは現状の採用評価、potentialは好条件時。未完成プールでは不足時も標準値を維持。構築条件の仮説。成立率は未測定。色や手順を確認し、重複加点しない。',
                owned={n:describe(n,False) for n in sorted(pool) if n in RULE},
                offered={n:describe(n,True) for n in sorted(set(pack)) if n in RULE})


if __name__=='__main__':
    from pathlib import Path
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('name',nargs='?')
    parser.add_argument('--deck',type=Path)
    args = parser.parse_args()
    if args.name and args.name not in TABLE:
        parser.error('Unknown card')
    if args.deck:
        from judge import parse_deck
        deck = parse_deck(args.deck.read_text(encoding='utf8'))
        support = Support(deck,deck=True)
        if args.name and args.name not in deck:
            parser.error('Card missing from deck')
        result = {n:support.report(n) for n in ([args.name] if args.name else deck)}
    else:
        result = {n:prior(n) for n in ([args.name] if args.name else TABLE)}
    print(json.dumps(result,ensure_ascii=False,indent=2))
