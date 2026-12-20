import unittest
from collections import Counter

from judge import evidence, parse_deck, requirements, reverse, review


class JudgeTest(unittest.TestCase):
    def setUp(self):
        self.info = {
            'Island': {}, 'Mountain': {},
            'Body': {'type': 'Creature', 'manaCost': '{1}{U}'},
            'Spell': {'type': 'Instant', 'manaCost': '{R}'},
        }
        self.a = Counter(Island=9, Mountain=8, Body=1, Spell=22)
        self.b = Counter(Island=9, Mountain=8, Body=23)
        self.state = evidence(self.a, self.b, self.info, 19, 500)

    def test_cost(self):
        self.assertEqual(requirements('{R/W}{R/W}', ['U','R']), [(0,2)])
        self.assertEqual(requirements('{R/W}{R/W}', ['R','W']), [(0,2),(1,1),(2,0)])
        self.assertEqual(requirements('{R}{W}', ['U','R']), [])
        self.assertEqual(requirements('{X}{R}', ['R']), [])

    def test_copies_and_coupling(self):
        a, b = [self.state[k]['play'] for k in 'AB']
        self.assertEqual(a['t2_body_then_t3_body'], 0)
        self.assertGreater(a['t2_body_then_t3_noncreature'], 0)
        self.assertEqual(b['t2_body_then_t3_noncreature'], 0)
        self.assertEqual(a['t5_five_lands'], b['t5_five_lands'])
        self.assertEqual(reverse(self.state), evidence(self.b,self.a,self.info,19,500))
        self.assertEqual(self.state['only_A'], {'Spell': 22})

    def test_parse(self):
        self.assertEqual(parse_deck("Deck\n9 Island\n8 Mountain\n23 Body"), self.b)
        with self.assertRaises(ValueError):
            parse_deck('39 Island')

    def test_verdict(self):
        def reply(winner):
            fields = 'plan_A plan_B key_difference fast_opponent stalled_board removal_heavy counterargument uncertainty'
            return dict(dict.fromkeys(fields.split(), 'example'), cards=['Body'], winner=winner)
        self.assertEqual(review(self.state, lambda _:reply('A'))['verdict'], 'inconsistent')
        self.assertEqual(review(self.state, lambda s:reply('A' if s['A']['creatures']==1 else 'B'))['verdict'], 'A')
        with self.assertRaises(ValueError):
            review(self.state, lambda _:dict(reply('tie'), cards=['Missing']))


if __name__ == '__main__':
    unittest.main()
