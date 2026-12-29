"""Dashboard: equity curve, returns against SPY, drawdown state, fills, and GET-only reads.

A fake Alpaca API answers every request; nothing reaches Alpaca.
"""

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

import requests

from intraday_research import paper_mix
from intraday_research.dashboard import ACCOUNTS, DATA, PAPER, build

# 21 October 2026, 14:00 New York: the market is open, so the live point is dated today.
NOW = datetime(2026, 10, 21, 18, 0, tzinfo=UTC)
DAY = 86400
OCT19 = 1792382400  # 2026-10-19 00:00 New York


class Reply:
    def __init__(self, body, code=200):
        self.body, self.status_code, self.ok, self.text = body, code, code < 400, ""

    def json(self):
        return self.body


class FakeSession:
    """Answers the reads the page makes and fails the test on anything that could send."""

    def __init__(self, history, equity, spy, positions=(), orders=(), fail=False):
        self.headers, self.calls = {}, []
        self.history, self.equity, self.spy = history, equity, spy
        self.positions, self.orders, self.fail = list(positions), list(orders), fail

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        if self.fail == "dns":
            raise requests.ConnectionError("Failed to resolve 'paper-api.alpaca.markets'")
        if self.fail:
            return Reply({}, 500)
        if url == DATA + "/v2/stocks/bars":
            first = params["start"][:10]
            bars = [{"t": f"{d}T04:00:00Z", "c": c} for d, c in self.spy if d >= first]
            return Reply({"bars": {"SPY": bars}, "next_page_token": None})
        path = url[len(PAPER) :]
        if path == "/v2/account/portfolio/history":
            return Reply({"timestamp": [t for t, _ in self.history],
                          "equity": [e for _, e in self.history]})  # fmt: skip
        if path == "/v2/account":
            return Reply({"equity": str(self.equity)})
        if path == "/v2/positions":
            return Reply(self.positions)
        if path == "/v2/orders":
            return Reply(self.orders)
        raise AssertionError(f"unexpected read {url}")

    def post(self, *args, **kwargs):
        raise AssertionError("the dashboard must never send anything")

    delete = patch = put = post


def order(symbol, side, qty, price, at):
    return {"symbol": symbol, "side": side, "filled_qty": str(qty), "status": "filled",
            "filled_avg_price": str(price), "filled_at": at}  # fmt: skip


SPY = [("2026-10-16", 600.0), ("2026-10-19", 606.0), ("2026-10-20", 603.0),
       ("2026-10-21", 612.0)]  # fmt: skip


def sessions():
    fixed = FakeSession(
        history=[(OCT19 - 3 * DAY, 100_000.0), (OCT19, 100_050.0), (OCT19 + DAY, 100_204.0)],
        equity=99_000.0, spy=SPY,
        positions=[{"symbol": "HYG", "qty": "256", "side": "long", "market_value": "19687.68",
                    "unrealized_plpc": "0.0012"}],
        orders=[order("HYG", "buy", 256, 76.8, "2026-10-20T13:31:00Z"),
                order("LQD", "buy", 52, 103.31, "2026-10-19T13:30:05Z"),
                {"symbol": "XLE", "side": "buy", "filled_qty": "0", "status": "expired",
                 "filled_avg_price": None, "filled_at": None}],
    )  # fmt: skip
    mix = FakeSession(
        history=[(OCT19, 0.0), (OCT19 + DAY, 100_302.0)], equity=101_000.0, spy=SPY,
        positions=[{"symbol": "META", "qty": "7", "side": "long", "market_value": "5000",
                    "unrealized_plpc": "-0.02"},
                   {"symbol": "TLT", "qty": "-10", "side": "short", "market_value": "-800",
                    "unrealized_plpc": "0.01"}],
        orders=[order("META", "buy", 7, 700.0, "2026-10-20T13:30:20Z")],
    )  # fmt: skip
    return {"fixed": fixed, "mix": mix}


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "index.html"

    def tearDown(self):
        self.tmp.cleanup()

    def test_curve_returns_and_drawdown(self):
        _, results = build(self.out, NOW, sessions())
        fixed, mix = results["fixed"], results["mix"]
        self.assertEqual(fixed["dates"], ["2026-10-16", "2026-10-19", "2026-10-20", "2026-10-21"])
        self.assertEqual(fixed["equity"], [100_000.0, 100_050.0, 100_204.0, 99_000.0])
        self.assertAlmostEqual(fixed["total_return"], -0.01)
        self.assertAlmostEqual(fixed["spy_return"], 0.02)
        self.assertAlmostEqual(fixed["drawdown"], 99_000 / 100_204 - 1)
        self.assertEqual(fixed["state"][0], "good")
        # The mix starts at the 19 October close; a zero-equity history point is dropped.
        self.assertEqual(mix["dates"], ["2026-10-19", "2026-10-20", "2026-10-21"])
        self.assertAlmostEqual(mix["spy_return"], 612 / 606 - 1)
        self.assertAlmostEqual(mix["drawdown"], 0.0)

    def test_fills_skip_unfilled_orders_and_positions_carry_weights(self):
        _, results = build(self.out, NOW, sessions())
        fills = results["fixed"]["fills"]
        self.assertEqual([f["symbol"] for f in fills], ["HYG", "LQD"])
        self.assertAlmostEqual(fills[0]["value"], 256 * 76.8)
        held = results["mix"]["positions"]
        self.assertEqual([(p["symbol"], p["kind"]) for p in held], [("META", "Stock"),
                                                                    ("TLT", "ETF")])  # fmt: skip
        self.assertAlmostEqual(held[1]["weight"], -800 / 101_000)

    def test_drawdown_states(self):
        deep = sessions()
        deep["fixed"].equity, deep["mix"].equity = 85_000.0, 70_000.0
        _, results = build(self.out, NOW, deep)
        self.assertEqual(results["fixed"]["state"][0], "serious")  # past −14.3%
        self.assertEqual(results["mix"]["state"][0], "critical")  # at the −30% review line

    def test_one_failing_account_leaves_the_other_on_the_page(self):
        both = sessions()
        both["mix"].fail = True
        out, results = build(self.out, NOW, both)
        self.assertIn("error", results["mix"])
        page = out.read_text()
        self.assertIn("Couldn't read this account", page)
        self.assertIn(ACCOUNTS[0]["name"], page)
        self.assertIn("HYG", page)

    def test_the_mix_card_shows_the_stock_rules_drawdown_lines_from_paper_mix(self):
        out, _ = build(self.out, NOW, sessions())
        page = out.read_text()
        self.assertIn(
            "Backtest worst −22% (2017–2025, at the close); stop and review at −30%", page
        )
        self.assertNotIn("−14% (2017", page)
        # docs/paper-mix.md states the same two figures, so the page and the doc agree
        doc = " ".join(Path("docs/paper-mix.md").read_text().split())
        self.assertIn(f"worst drawdown was −{abs(paper_mix.BACKTEST_WORST_DRAWDOWN):.0%}", doc)
        self.assertIn(f"falls {abs(paper_mix.REVIEW_DRAWDOWN):.0%} below its peak", doc)

    def test_an_unreachable_network_says_so_with_the_last_good_read(self):
        build(self.out, NOW, sessions())  # both read: the last good time is recorded
        down = sessions()
        down["fixed"].fail = down["mix"].fail = "dns"
        later = datetime(2026, 10, 21, 19, 0, tzinfo=UTC)
        out, results = build(self.out, later, down)
        page = out.read_text()
        self.assertEqual(page.count("Network unavailable"), 2)
        self.assertIn("Last good read: 22 Oct, 02:00 Singapore", page)
        self.assertNotIn("resolve", page)
        self.assertTrue(all(r.get("offline") for r in results.values()))

    def write_noise(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        stat = {"total_return": 0.1, "sessions": 252, "sharpe": 0.8, "max_drawdown": -0.1,
                "alpha": 0.05, "alpha_t": 1.1, "beta": -0.05, "spy_sharpe": 1.1}  # fmt: skip
        summary = {sc: dict(stat) for sc in ["gross", "base", "stress", "harsh", "delay"]}
        variants = ["N1-noise-band-SPY", "N2-noise-band-QQQ"]
        dev = {v: {"passes_development": True, "summary": summary} for v in variants}
        halves = {"2024-06-03..2025-02-28": {"alpha": 0.2, "alpha_t": 1.6},
                  "2025-03-03..2025-12-31": {"alpha": -0.1, "alpha_t": -0.5}}  # fmt: skip
        gates = {"sharpe_above_spy": False, "alpha_t": False, "alpha_positive_each_half": False,
                 "pass": False}  # fmt: skip
        held = {v: {"summary": summary, "stress": {**stat, "halves": halves}, "gates": gates}
                for v in variants}  # fmt: skip
        days = ["2024-06-03", "2024-06-04", "2025-03-03", "2025-03-04"]
        series = {"development": {v: {"base": dict.fromkeys(days, 0.001)} for v in variants},
                  "heldout": {v: {"base": dict.fromkeys(days, 0.001)} for v in variants},
                  "spy": dict.fromkeys(days, 0.002)}  # fmt: skip
        for name, body in [("development.json", dev), ("development-fixed.json", dev),
                           ("heldout.json", held), ("series.json", series)]:  # fmt: skip
            (folder / name).write_text(json.dumps(body))

    def test_the_noise_band_tab_builds_from_local_files(self):
        noise = Path(self.tmp.name) / "noise-band"
        self.write_noise(noise)
        out, _ = build(self.out, NOW, sessions(), noise=noise)
        page = out.read_text()
        self.assertIn('data-tab="noise"', page)
        self.assertIn("failed the held-out gates", page)
        self.assertIn("SPY 0.26 bp base", page)  # measured friction, from the cost amendment
        self.assertIn("<svg viewBox", page)
        self.assertIn("monthly alpha", page)
        self.assertIn(ACCOUNTS[0]["name"], page)  # the paper accounts are still on the page

    def test_the_page_builds_without_the_noise_band_files(self):
        out, _ = build(self.out, NOW, sessions(), noise=Path(self.tmp.name) / "missing")
        page = out.read_text()
        self.assertIn("Couldn't read", page)
        self.assertIn("missing/development.json", page)
        self.assertIn(ACCOUNTS[1]["name"], page)
        self.assertIn("HYG", page)

    def test_only_reads_paper_and_data_hosts(self):
        both = sessions()
        build(self.out, NOW, both)
        for s in both.values():
            self.assertTrue(s.calls)
            self.assertTrue(all(u.startswith((PAPER + "/", DATA + "/")) for u in s.calls))


if __name__ == "__main__":
    unittest.main()
