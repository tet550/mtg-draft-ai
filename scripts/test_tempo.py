import unittest
from math import comb
from unittest.mock import patch
from subprocess import CompletedProcess

from benchmark_tempo import matched, t2_probability
from tempo import attach
from trk_cards import NAMES, ROOT


class TempoTest(unittest.TestCase):
    def test_exact_early(self):
        deck = [NAMES.index('Island')]*9 + [NAMES.index('Mountain')]*8
        deck += [NAMES.index('Worf, Honor-Bound Warrior')] + [NAMES.index('Humpback Whales')]*22
        def table(name):
            return [r.split('\t') for r in (ROOT/'data/trk'/name).read_text(encoding='utf8').splitlines()]
        p = t2_probability(deck, table('deck.tsv'), table('alsa.tsv'))
        self.assertAlmostEqual(p, (comb(39,7)-comb(31,7)-8*comb(31,6))/comb(40,8))

    def test_matched_once(self):
        rows = [('WB','gold','0.5',w,8,()) for w in (7, 3, 1, 7)]
        self.assertEqual(matched(rows), [(0,2)])

    @patch('pathlib.Path.exists', return_value=True)
    @patch('tempo.subprocess.run')
    def test_join(self, run, _exists):
        run.return_value = CompletedProcess([], 0, stdout=str(list(range(48)))+'\n'+str(list(range(48)))+'\n')
        state = {'scope':'', 'A':{'list':{'Mountain':40}}, 'B':{'list':{'Mountain':39,'Island':1}}}
        attach(state, 42, 100)
        self.assertEqual(state['A']['tempo']['draw']["power_t3"],26)
        a,b = run.call_args.kwargs['input'].splitlines()
        self.assertEqual(a.split()[:39], b.split()[:39])
