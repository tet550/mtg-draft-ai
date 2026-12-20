"""TRK-v2 threshold baseline for historical benchmarks only."""
from collections import Counter
from functools import lru_cache
import json
import re
from card_value import ARTIFACTS, TABLE
from conditional import RULE
from set_analysis import cards, partners, CACHE, MARU, RULES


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
