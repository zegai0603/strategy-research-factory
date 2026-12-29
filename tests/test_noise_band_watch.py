"""The X3 watch book on synthetic minutes: it books what round 2's X3 computes, catches up over
a gap, and books a session that does not count as skipped. No request is sent."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from intraday_research import noise_band as nb
from intraday_research import noise_band2 as n2
from intraday_research import noise_band_watch as nw
from tests.test_noise_band import session

ROUND2 = json.loads(Path(n2.REGISTRATION).read_text())
DATES = list(nb.schedule("2020-01-02", "2020-03-31").index)


def fixture():
    """SPY a random walk with trending days, QQQ the same moves at 3x the price."""
    rng = np.random.default_rng(7)
    days = {"SPY": {}, "QQQ": {}}
    for k, d in enumerate(DATES):
        drift = 0.0004 * rng.choice([-1, 1]) if k % 3 == 0 else 0.0
        path = 100 * np.cumprod(1 + rng.normal(drift, 0.0008, 390))
        for s, x in [("SPY", 1.0), ("QQQ", 3.0)]:
            b = session(path * x)
            days[s][d] = {**b, "traded": np.ones(390, bool)}
    spy = pd.Series(0.001, index=DATES)
    return days, {"SPY": {DATES[20]: 0.5}, "QQQ": {}}, spy


def round2_x3(days, divs, sc):
    """Round 2's X3 over the whole fixture, as `noise_band2` runs it."""
    book = {s: {"days": days[s], "inp": nb.inputs(days[s], divs[s]), "extra": n2.extras(days[s]),
                "cost": n2.costs(ROUND2, s)} for s in nw.SYMBOLS}  # fmt: skip
    plan = n2.plan("agreement", book)
    return n2.simulate(book, plan, sc, 100_000.0, 0, 4.0, DATES)[0]


class Watch(unittest.TestCase):
    def test_it_books_round_2s_x3_trades_and_returns(self):
        days, divs, spy = fixture()
        start = {"base": 100_000.0, "stress": 100_000.0}
        first = nw.book_sessions(ROUND2, days, divs, spy, DATES[:30], start)
        after = {"base": first[-1]["equity"], "stress": first[-1]["stress_equity"]}
        rows = pd.DataFrame(first + nw.book_sessions(ROUND2, days, divs, spy, DATES[30:], after))
        for sc in ["base", "stress"]:
            want = round2_x3(days, divs, sc)
            self.assertGreater(want.trades.sum(), 10)
            np.testing.assert_array_equal(rows.trades, want.trades)
            np.testing.assert_allclose(rows[f"{sc}_return"], want["return"], rtol=0, atol=1e-15)
        self.assertEqual(list(rows.status[:15]), ["skipped"] * 15)  # no 15 sessions of history

    def test_a_run_after_a_gap_books_every_missed_session_once(self):
        days, divs, spy = fixture()
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "reg.json"
            reg.write_text(json.dumps({"start_session": DATES[20], "equity": 100_000.0,
                                       "round2": n2.REGISTRATION, "sha256": {}}))  # fmt: skip
            close = lambda d: pd.Timestamp(f"{d} 16:30", tz=nb.TZ).tz_convert("UTC")
            with (mock.patch.object(nw, "REGISTRATION", str(reg)),
                  mock.patch.object(nw, "build", return_value=(days, divs, spy))):  # fmt: skip
                self.assertEqual(nw.run(close(DATES[19]), tmp), [])
                self.assertEqual(len(nw.run(close(DATES[24]), tmp)), 5)
                self.assertEqual(nw.run(close(DATES[24]), tmp), [])
                self.assertEqual(len(nw.run(close(DATES[-1]), tmp)), len(DATES) - 25)
            book = pd.read_csv(Path(tmp) / "equity.csv")
        self.assertEqual(list(book.session), DATES[20:])
        once = pd.DataFrame(nw.book_sessions(ROUND2, days, divs, spy, DATES[20:],
                                             {"base": 1e5, "stress": 1e5}))  # fmt: skip
        self.assertGreater(once.trades.sum(), 0)
        for k in ["trades", "base_return", "stress_return", "equity", "stress_equity"]:
            np.testing.assert_allclose(book[k], once[k], rtol=1e-12)

    def test_a_session_that_does_not_count_is_skipped_flat_with_its_reason(self):
        days, divs, spy = fixture()
        d = DATES[25]
        del days["QQQ"][d]
        row = nw.book_sessions(ROUND2, days, divs, spy, [d], {"base": 1e5, "stress": 1e5})[0]
        self.assertEqual(row["status"], "skipped")
        self.assertIn("QQQ: more than 5% of minutes missing", row["reason"])
        self.assertEqual((row["trades"], row["base_return"], row["equity"]), (0, 0.0, 1e5))
        self.assertEqual(row["spy_return"], 0.001)


if __name__ == "__main__":
    unittest.main()
