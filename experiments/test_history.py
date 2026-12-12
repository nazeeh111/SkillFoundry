import unittest

from skillfoundry import Record, Selector, Strategy, decide
from skillfoundry.core import DIALECT, GLOSSARY, Signal

from . import history


class HistoryTests(unittest.TestCase):
    def setUp(self):
        a, b = DIALECT, GLOSSARY
        self.signal = Signal("empty", ("request",))
        signs = (0, 0, 0, 0, 0)
        self.rows = [
            Record("a", self.signal, signs, (a, a | b)),
            Record("b", self.signal, signs, (b, a | b)),
        ]
        self.pair = Record("x", self.signal, signs, (a | b,))

    def test_pair_can_be_retrieved_even_if_never_minimal(self):
        self.assertEqual(history.best(self.rows, 1), DIALECT)
        self.assertEqual(history.best(self.rows, 2), DIALECT | GLOSSARY)
        self.assertEqual(history.best(self.rows, 5, True), DIALECT | GLOSSARY)
        s = history.novelty(self.rows, [self.pair, *self.rows])
        self.assertEqual(s["hard_jobs_requiring_pair"], 1)
        self.assertEqual(s["no_previously_minimal_pair"], 1)
        self.assertEqual(s["some_pair_previously_helped"], 1)
        self.assertEqual(s["components_seen_separately"], 1)
        self.assertEqual(history.novelty([self.pair], [self.pair])["components_seen_separately"], 0)
        self.assertEqual(history.novelty([self.pair], [self.pair])["no_previously_minimal_pair"], 0)

    def test_same_transcript(self):
        model = Selector(self.rows, Strategy())

        def control(s, ask):
            return history.retrieve(s, ask, solved=self.rows, k=2, acquisition=model)

        expected = decide(model, self.signal, self.pair.observe)
        result = decide(control, self.signal, self.pair.observe)
        self.assertEqual(result.probes, expected.probes)
        self.assertEqual(result.mask, DIALECT | GLOSSARY)
        self.assertEqual(history.ranked(self.signal, result.probes, self.rows), self.rows)
