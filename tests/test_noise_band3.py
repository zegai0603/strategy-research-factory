"""Noise-band round 3 on synthetic minutes: k widens both bounds, exits use the wider bounds,
and k = 1 is round 2. No request is sent."""

import unittest

import numpy as np

from intraday_research import noise_band2 as n2
from intraday_research import noise_band3 as n3
from tests.test_noise_band import inp, session


def bars(path):
    return {**session(path), "traded": np.ones(390, bool)}


class Width(unittest.TestCase):
    def test_k_scales_the_distance_from_the_levels(self):
        x = {"d": inp(100.0, 100.0, sigma=0.01)}
        for move, k, want in [(1.016, 1.0, 1), (1.016, 1.5, 1), (1.016, 2.0, 0),
                              (0.984, 1.5, -1), (0.984, 2.0, 0)]:  # fmt: skip
            b = bars(np.r_[np.full(29, 100.0), np.full(361, 100.0 * move)])
            self.assertEqual(n2.targets(b, n3.widen(x, k)["d"])[30], want, (move, k))

    def test_an_exit_comes_when_price_falls_back_inside_the_wider_bound(self):
        x = {"d": inp(100.0, 100.0, sigma=0.01)}
        path = np.r_[np.full(29, 100.0), np.full(30, 102.5), np.full(331, 101.8)]
        self.assertEqual(n2.changes(n2.targets(bars(path), n3.widen(x, 2.0)["d"])), {30: 1, 60: 0})
        self.assertEqual(n2.changes(n2.targets(bars(path), x["d"])), {30: 1})  # k = 1 holds

    def test_k_of_1_is_round_2(self):
        rng = np.random.default_rng(3)
        for _ in range(30):
            b = bars(100 * np.cumprod(1 + rng.normal(0, 0.001, 390)))
            x = {"d": inp(100.0, 100.0 * (1 + rng.normal(0, 0.003)), sigma=0.002)}
            self.assertEqual(n2.targets(b, n3.widen(x, 1.0)["d"]), n2.targets(b, x["d"]))
        self.assertIsNone(n3.widen({"d": {"sigma": None}}, 2.0)["d"]["sigma"])


if __name__ == "__main__":
    unittest.main()
