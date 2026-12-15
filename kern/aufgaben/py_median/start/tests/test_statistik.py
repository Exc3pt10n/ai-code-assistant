import unittest

from statistik import median, mittelwert


class StatistikTest(unittest.TestCase):
    def test_mittelwert(self):
        self.assertEqual(mittelwert([1, 2, 3]), 2)

    def test_median_ungerade(self):
        self.assertEqual(median([3, 1, 2]), 2)
