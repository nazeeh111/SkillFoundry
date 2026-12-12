import unittest

from . import ties


class SelectionTests(unittest.TestCase):
    def test_mixed_search_contains_each_schedule_and_both_decoders(self):
        menus = ties.menus()
        self.assertEqual({len(k) for k in menus.values()}, {24})
        fixed = set(menus["conditional"] + menus["compose"])
        self.assertEqual(fixed, set(menus["mixed-native"] + menus["mixed-prior"]))
        self.assertEqual(
            menus["mixed-native"][:4],
            ["conditional/00", "compose/00", "conditional/02", "compose/02"],
        )
        self.assertTrue(all(int(k.split("/")[1]) % 2 == 1 for k in menus["mixed-prior"]))

    def test_exact_tie_and_validation_deletion(self):
        keys = ties.menus()["conditional"]
        valid = {k: [0, 0, 0] for k in keys}
        valid[keys[0]] = [94, 0, 94]
        valid[keys[1]] = [100, 88, 0]
        valid[keys[2]] = [0, 88, 88]
        train = {k: i for i, k in enumerate(keys)}
        result = ties.select(keys, valid, train)
        self.assertEqual(result["max_points"], 188)
        self.assertEqual(result["ties"], keys[:2])
        self.assertEqual(result["first"], keys[0])
        self.assertEqual(result["training_tiebreak"], keys[1])
        self.assertEqual(result["omit_one_winners"], [keys[2], keys[0], keys[1]])
        self.assertEqual(result["omit_one_changes"], 2)
        with self.assertRaises(ValueError):
            ties.select(keys[:-1], valid, train)
        with self.assertRaises(ValueError):
            ties.select(keys[:-1] + keys[:1], valid, train)
