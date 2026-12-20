"""TRK v1 card priors. No game data, pick order, rarity or external calls."""
import argparse
import csv
import json
from math import comb, isfinite
import re
import sys
from trk_cards import NAMES, ROOT

DATA = ROOT/'data/trk'
KINDS = {row[0]:row[1] for row in csv.reader(
    (DATA/'deck.tsv').read_text(encoding='utf8').splitlines(), delimiter='\t')}
ARTIFACTS = set((DATA/'artifacts.txt').read_text(encoding='utf8').splitlines())
PARTS = ('board','hand','exchange','later')


def load():
    table = {}
    with (DATA/'card_value.tsv').open(encoding='utf8') as f:
        for row in csv.DictReader(f,delimiter='\t'):
            name = row['name']
            grade = float(row['grade'])
            if (name in table or not row['context'] or not 0 <= grade <= 5
                    or not (grade*2).is_integer()):
                raise ValueError(f'Invalid grade, context or duplicate: {name}')
            item = dict(grade=grade,context=row['context'])
            if KINDS[name] != 'land':
                item.update({k:float(row[k]) for k in PARTS})
                if not all(isfinite(item[k]) for k in PARTS):
                    raise ValueError(name)
            elif any(row[k] for k in PARTS):
                raise ValueError(f'Unexpected land value: {name}')
            table[name] = item
    if set(table) != set(NAMES):
        raise ValueError('Card value table does not cover the catalog')
    return table


TABLE = load()


def hit(targets, depth):
    return 1 - comb(39-targets,depth)/comb(39,depth)


def card(name, deck=None):
    if name not in TABLE:
        raise ValueError(f'Unknown TRK card: {name}')
    item = TABLE[name].copy()
    if 'board' not in item:
        return item
    if deck is not None:
        tag = item['context']
        if tag == 'copies':
            n = deck[name]
            item['hand'] = (n-1)*30/39/n  # first search shared over all copies
        elif tag == 'artifact_search':
            item['hand'] = hit(sum(n for c,n in deck.items() if c in ARTIFACTS),6)
        elif tag == 'spell_search':
            item['hand'] = hit(sum(n for c,n in deck.items() if KINDS[c]=='spell'),4)
    item['gross'] = round(sum(item[k] for k in PARTS),6)
    item['net'] = round(item['gross']-1,6)
    return item


def evaluate(deck):
    if sum(deck.values()) != 40 or any(type(n)!=int or n<=0 for n in deck.values()):
        raise ValueError('Expected 40 cards with positive integer counts')
    if set(deck)-TABLE.keys():
        raise ValueError(f'Unknown cards: {sorted(set(deck)-TABLE.keys())}')
    cards = {name:dict(count=n,**card(name,deck)) for name,n in deck.items()}
    spells = [v for v in cards.values() if 'gross' in v]
    count = sum(v['count'] for v in spells)
    if not count:
        raise ValueError('Expected at least one nonland')
    means = {k:round(sum(v[k]*v['count'] for v in spells)/count,6)
             for k in (*PARTS,'gross','net','grade')}
    return dict(version='TRK-v1',nonlands=count,mean=means,cards=cards)


if __name__=='__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('name',nargs='?',help='Exact name, otherwise read a 40-card deck on stdin')
    args = p.parse_args()
    try:
        if args.name:
            output = {args.name:card(args.name)}
        else:
            from judge import parse_deck
            text = sys.stdin.read()
            if text.startswith('alsa curve='):
                blocks = re.findall(r"^Deck\n((?:[0-9]+ [^\n]+(?:\n|$))+)", text, re.M)
                output = {k:evaluate(parse_deck(b)) for k,b in zip(('alsa','curve'),blocks,strict=True)}
            else:
                output = evaluate(parse_deck(text))
        print(json.dumps(output,ensure_ascii=False,indent=2))
    except ValueError as err:
        p.error(str(err))
