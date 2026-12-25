import unittest
import stats


class TestStats(unittest.TestCase):
    def test_odd(self):
        out = stats.summarize([3, 1, 2])
        self.assertEqual(out["mean"], 2)
        self.assertEqual(out["median"], 2)

    def test_even(self):
        out = stats.summarize([10, 2, 4, 8])
        self.assertAlmostEqual(out["mean"], 6.0)
        self.assertAlmostEqual(out["median"], 6.0)


if __name__ == "__main__":
    unittest.main()
