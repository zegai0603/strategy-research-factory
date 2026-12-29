"""Round 3b's controls: entries move within their year but stay more than a holding period
from the event. Fixtures are synthetic; no snapshot is read."""

import unittest

import numpy as np
import pandas as pd

from intraday_research import stock_events3b as s3b


class Controls(unittest.TestCase):
    def setUp(self):
        days = [str(d.date()) for d in pd.bdate_range("2018-01-01", "2018-12-31")]
        self.elig = pd.DataFrame(True, index=days, columns=["A", "B"])
        self.elig.iloc[:50, 1] = False

    def test_no_control_lands_within_a_holding_period_of_the_event(self):
        sig = {100: [("A", 1, 2.5)], 120: [("B", -1, 3.0)]}
        for seed in range(50):
            got = s3b.moved_clear(sig, self.elig, np.random.default_rng(seed), hold=20)
            for d, entries in got.items():
                for t, side, score in entries:
                    event = 100 if t == "A" else 120
                    self.assertGreater(abs(d - event), 20)
                    self.assertEqual(self.days_year(d), "2018")
                    self.assertTrue(self.elig.iat[d, self.elig.columns.get_loc(t)])
                    self.assertEqual((side, score), (1, 2.5) if t == "A" else (-1, 3.0))

    def test_an_entry_with_nowhere_to_go_stays(self):
        elig = self.elig.copy()
        elig.iloc[:, 0] = False
        elig.iloc[95:106, 0] = True
        got = s3b.moved_clear({100: [("A", 1, 1.0)]}, elig, np.random.default_rng(0), hold=20)
        self.assertEqual(got, {100: [("A", 1, 1.0)]})

    def days_year(self, d):
        return self.elig.index[d][:4]


if __name__ == "__main__":
    unittest.main()
