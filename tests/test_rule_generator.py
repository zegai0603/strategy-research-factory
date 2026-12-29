"""Rule generator: causal signals, the hash-chained registry, duplicates, controls, hurdles,
held-out receipts, the shelf cap and mutation. Fixtures are synthetic; no snapshot is read."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from intraday_research import ledger_books
from intraday_research import rule_generator as rg

CFG = json.loads(Path(rg.CONFIG).read_text())
GRAMMAR = CFG["grammar"]
TICKERS = [f"T{i:02d}" for i in range(12)]


def synthetic(seed=0, n=420):
    rng = np.random.default_rng(seed)
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2016-01-04", periods=n)]
    walk = 50 * np.exp(np.cumsum(rng.normal(0, 0.02, (n, len(TICKERS))), axis=0))
    close = pd.DataFrame(walk, index=days, columns=TICKERS)
    open_ = close.shift(1).fillna(close) * np.exp(rng.normal(0, 0.01, close.shape))
    volume = pd.DataFrame(rng.lognormal(10, 0.5, close.shape), index=days, columns=TICKERS)
    spy = pd.Series(300 * np.exp(np.cumsum(rng.normal(0, 0.01, n))), index=days)

    def events(p):
        return pd.DataFrame((rng.random(close.shape) < p).astype(int), index=days,
                            columns=TICKERS)  # fmt: skip

    return {"close": close, "open": open_, "volume": volume,
            "switch": pd.DataFrame(False, index=days, columns=TICKERS),
            "mask": pd.DataFrame(True, index=days, columns=TICKERS), "spy_close": spy,
            "spy_ret": spy.pct_change(),
            "groups": [{"name": "a", "tickers": TICKERS[:6]}, {"name": "b", "tickers": TICKERS[6:]}],
            "news": events(0.1), "unscheduled": events(0.03), "results": events(0.02),
            "short_ratio": pd.DataFrame(rng.uniform(0.3, 0.6, close.shape), index=days,
                                        columns=TICKERS)}  # fmt: skip


def perturbed_after(data, t, seed=1):
    rng = np.random.default_rng(seed)
    out = {}
    for k, v in data.items():
        if isinstance(v, pd.DataFrame) and v.dtypes.iloc[0] != bool:
            v = v.astype(float)
            v.iloc[t + 1 :] = v.iloc[t + 1 :].to_numpy() * rng.uniform(
                0.3, 3, v.iloc[t + 1 :].shape
            )
        elif isinstance(v, pd.Series):
            v = v.copy()
            v.iloc[t + 1 :] = v.iloc[t + 1 :].to_numpy() * rng.uniform(0.3, 3, len(v) - t - 1)
        out[k] = v
    return out


# Blocks batch-0001 drew that the current grammar no longer does; the code still evaluates them
RETIRED = {"trigger": [k for k in rg.NOT_LIVE if k != "dollar60-top-half"],
           "universe": ["dollar60-top-half"]}  # fmt: skip


def specs_covering_grammar():
    """One spec per block value, current and retired, each varied from a plain base."""
    base = {"trigger": "rsi2<10", "context": "none", "universe": "none", "side": "long",
            "hold": 5}  # fmt: skip
    return [{**base, b: v} for b in rg.BLOCKS for v in GRAMMAR[b] + RETIRED.get(b, [])]


class Causality(unittest.TestCase):
    def test_bars_after_t_never_change_signals_at_or_before_t(self):
        data = synthetic()
        t = 360
        other = perturbed_after(data, t)
        a, b = rg.Blocks(data), rg.Blocks(other)
        seen = 0
        for spec in specs_covering_grammar():
            sa, sb = rg.signals(a, spec), rg.signals(b, spec)
            for d in range(t + 1):
                self.assertEqual(sa.get(d, []), sb.get(d, []), (spec, d))
            seen += sum(len(v) for d, v in sa.items() if d <= t)
        self.assertGreater(seen, 0)

    def test_every_block_can_fire_on_synthetic_data(self):
        a = rg.Blocks(synthetic())
        for name in GRAMMAR["trigger"] + RETIRED["trigger"]:
            hit, _ = a.get("trigger", name)
            if not name.startswith(("group3z", "short-p")):  # too rare on random walks
                self.assertTrue(hit.to_numpy().any(), name)

    def test_entries_at_uses_data_through_the_session_only(self):
        data = synthetic()
        full = rg.Blocks(data)
        for spec in specs_covering_grammar()[::5]:
            for t in (300, 380):
                day = data["close"].index[t]
                self.assertEqual(rg.entries_at(data, spec, day), rg.signals(full, spec).get(t, []))


class Registry(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "registry.jsonl"

    def tearDown(self):
        self.dir.cleanup()

    def test_append_only_hash_chain(self):
        rng = np.random.default_rng(0)
        first = [rg.draw(GRAMMAR, rng) for _ in range(3)]
        rg.register(self.path, first, "batch-0001", "abc", "def")
        before = self.path.read_text()
        rg.register(
            self.path, [rg.draw(GRAMMAR, rng) for _ in range(2)], "batch-0002", "abc", "def"
        )
        self.assertTrue(self.path.read_text().startswith(before))
        self.assertEqual(rg.verify(self.path), [])
        lines = self.path.read_text().splitlines()
        self.assertEqual(json.loads(lines[0])["prev"], rg.GENESIS)
        tampered = json.loads(lines[1])
        tampered["spec"]["hold"] = 20 if tampered["spec"]["hold"] != 20 else 5
        lines[1] = json.dumps(tampered, sort_keys=True)
        self.path.write_text("\n".join(lines) + "\n")
        problems = rg.verify(self.path)
        self.assertTrue(any("line 2" in p for p in problems))
        self.assertTrue(any("line 3" in p for p in problems))

    def test_rules_are_registered_before_any_return_is_computed(self):
        out = Path(self.dir.name)

        def load(cfg):
            lines = (out / "registry.jsonl").read_text().splitlines()
            self.assertEqual(len(lines), CFG["batch_size"])
            raise RuntimeError("stop before computing")

        with self.assertRaises(RuntimeError):
            rg.run_batch(CFG, out, load=load, batch_id="batch-0001")
        self.assertEqual(rg.verify(out / "registry.jsonl"), [])

    def test_duplicates_are_never_generated_again(self):
        small = {**GRAMMAR, "trigger": ["news"], "context": ["none"], "universe": ["none"],
                 "side": ["long"], "hold": [5, 10]}  # fmt: skip
        seen = {rg.spec_hash({"trigger": "news", "context": "none", "universe": "none",
                              "side": "long", "hold": 5})}  # fmt: skip
        out = rg.generate(small, [], seen, 20, 1)
        self.assertEqual([s["hold"] for s in out], [10])
        self.assertEqual(rg.generate(small, [], seen | {rg.spec_hash(out[0])}, 20, 1), [])

    def test_batches_are_reproducible_from_their_id(self):
        a = rg.generate(GRAMMAR, [], set(), 20, rg.seed_of("batch-0007"))
        b = rg.generate(GRAMMAR, [], set(), 20, rg.seed_of("batch-0007"))
        self.assertEqual(a, b)
        self.assertEqual(len({rg.spec_hash(s) for s in a}), 20)


class Controls(unittest.TestCase):
    def test_control_keeps_each_entrys_ticker_side_and_year(self):
        blocks = rg.Blocks(synthetic())
        sig = rg.signals(blocks, {"trigger": "news", "context": "none", "universe": "none",
                                  "side": "short", "hold": 5})  # fmt: skip
        days = blocks.index

        def keys(s):
            return sorted((t, side, days[d][:4]) for d, es in s.items() for t, side, _ in es)

        moved = rg.control(sig, blocks.elig, 3)
        self.assertEqual(keys(moved), keys(sig))
        self.assertNotEqual(sorted(moved), sorted(sig))
        E = blocks.elig.to_numpy()
        for d, es in moved.items():
            for t, _, _ in es:
                self.assertTrue(E[d, blocks.columns.get_loc(t)])


class Hurdles(unittest.TestCase):
    def test_sharpe_hurdle_rises_with_trials(self):
        sr = [0.01, -0.02, 0.03, 0.0]
        bars = [rg.sharpe_benchmark(sr, 1000, n) for n in (10, 44, 100, 1000)]
        self.assertEqual(bars, sorted(bars))
        self.assertLess(bars[0], bars[-1])

    def test_alpha_t_hurdle_rises_with_rules_sent(self):
        ts = [rg.bonferroni_t(k) for k in (1, 2, 5, 20, 100)]
        self.assertEqual(ts, sorted(ts))
        self.assertEqual(ts[0], 2.0)
        self.assertGreater(ts[-1], 3.0)


SPEC = {"trigger": "news", "context": "none", "universe": "none", "side": "long", "hold": 5}


class Heldout(unittest.TestCase):
    def test_refuses_development_failures(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                rg.heldout(None, None, {}, SPEC, {"passes_development": False}, CFG, d)
            self.assertFalse((Path(d) / "heldout-receipts.json").exists())

    def test_receipt_comes_first_and_a_second_run_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(AttributeError):  # no study: fails after the receipt
                rg.heldout(None, None, {}, SPEC, {"passes_development": True}, CFG, d)
            receipts = json.loads((Path(d) / "heldout-receipts.json").read_text())
            self.assertIn(rg.spec_hash(SPEC), receipts)
            with self.assertRaisesRegex(ValueError, "already run"):
                rg.heldout(None, None, {}, SPEC, {"passes_development": True}, CFG, d)


class Shelf(unittest.TestCase):
    def test_full_shelf_stops_generation(self):
        with tempfile.TemporaryDirectory() as d:
            rng = np.random.default_rng(0)
            rules = [{"spec": rg.draw(GRAMMAR, rng)} for _ in range(CFG["shelf_cap"])]
            (Path(d) / "shelf.json").write_text(json.dumps({"rules": rules, "books_started": 0}))
            self.assertIsNone(rg.run_batch(CFG, Path(d), load=None))
            self.assertFalse((Path(d) / "registry.jsonl").exists())

    def test_half_the_batch_mutates_the_shelf(self):
        shelf = [{"trigger": "ret3z<=-2", "context": "none", "universe": "none", "side": "long",
                  "hold": 5}]  # fmt: skip
        out = rg.generate(GRAMMAR, shelf, set(), 20, 2)
        changed = [sum(s[b] != shelf[0][b] for b in rg.BLOCKS) for s in out[:10]]
        self.assertEqual(changed, [1] * 10)

    def test_every_drawn_or_mutated_rule_can_run_as_a_ledger_book(self):
        rng = np.random.default_rng(11)
        for spec in rg.generate(GRAMMAR, [], set(), 500, 3):
            self.assertIsNone(rg.live_reason(spec), spec)
            for _ in range(5):
                new = rg.mutate(spec, GRAMMAR, rng)
                self.assertIsNone(rg.live_reason(new), new)
        retired = {**rg.draw(GRAMMAR, rng), "trigger": "news", "universe": "dollar60-top-half"}
        live = rg.draw(GRAMMAR, rng)
        for spec in rg.generate(GRAMMAR, [retired, live], set(), 20, 4):
            self.assertIsNone(rg.live_reason(spec), spec)

    def test_mutation_changes_exactly_one_block(self):
        rng = np.random.default_rng(5)
        for _ in range(200):
            spec = rg.draw(GRAMMAR, rng)
            new = rg.mutate(spec, GRAMMAR, rng)
            self.assertEqual(sum(spec[b] != new[b] for b in rg.BLOCKS), 1)
            for b in rg.BLOCKS:
                self.assertIn(new[b], GRAMMAR[b])


READY = {"trigger": "rsi2<10", "context": "none", "universe": "none", "side": "long", "hold": 5}


def shelf_entry(spec, shelved="2026-11-02T01:00:00+00:00"):
    return {"spec": spec, "hash": rg.spec_hash(spec), "shelved": shelved,
            "forward": {"min_ledger_sessions": 120}}  # fmt: skip


def ledger_market(data, t, close_today, **today):
    """A book's market at session t: bars through t-1 plus a partial-day close at t."""
    index = pd.to_datetime(data["close"].index)
    px = {}
    for k in ["open", "high", "low", "close", "volume"]:
        f = data["close" if k in ("high", "low") else k].set_axis(index)
        f = f.assign(SPY=data["spy_close"].to_numpy()).iloc[: t + 1].copy()
        f.iloc[-1] = today.get(k, close_today if k == "close" else f.iloc[-1])
        px[k] = f
    return {"px": px, "members": set(TICKERS), "session": index[t], "mode": "close"}


class Ledger(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = Path(self.dir.name)
        (d / "groups.json").write_text(json.dumps({"groups": synthetic()["groups"]}))
        (d / "groups_reg.json").write_text(json.dumps({"successors": {}}))
        self.cfg = {**CFG, "out": str(d / "generator"),
                    "data": {**CFG["data"], "groups": str(d / "groups.json"),
                             "groups_registration": str(d / "groups_reg.json")}}  # fmt: skip
        self.config = d / "config.json"
        self.config.write_text(json.dumps(self.cfg))

    def tearDown(self):
        self.dir.cleanup()

    def write_shelf(self, *entries):
        folder = Path(self.cfg["out"])
        folder.mkdir(exist_ok=True)
        (folder / "shelf.json").write_text(json.dumps({"rules": list(entries)}))

    def test_empty_or_missing_shelf_gives_no_books(self):
        self.assertEqual(ledger_books.shelf_books(self.config), [])
        self.write_shelf()
        self.assertEqual(ledger_books.shelf_books(self.config), [])

    def test_one_shelf_rule_gives_two_books_with_the_forward_rule(self):
        short = {**READY, "side": "short"}
        self.write_shelf(shelf_entry(short), shelf_entry({**READY, "trigger": "news"}))
        books = ledger_books.shelf_books(self.config)
        rule_id = f"gen-{rg.spec_hash(short)[:12]}"
        self.assertEqual([b["id"] for b in books], [rule_id, f"{rule_id}-control"])
        rule, control = books
        for text in ["at least 120 ledger sessions", f"{rule_id}-control's",
                     "1 - 0.05/m", "ever started"]:  # fmt: skip
            self.assertIn(text, rule["pass_rule"])
        self.assertIn("not judged", control["pass_rule"])
        for b in books:
            self.assertEqual((b["registered"], b["spec"], b["allow_short"]),
                             ("2026-11-02", short, True))  # fmt: skip
            self.assertEqual(b["symbols"], ["SPY"])

    def test_a_shelf_entry_cannot_name_another_spec(self):
        bad = {**shelf_entry(READY), "spec": {**READY, "hold": 10}}
        with self.assertRaisesRegex(ValueError, "does not match"):
            rg.ledger_pair(bad, self.cfg)

    def test_live_entries_use_bars_through_yesterday_and_todays_close_only(self):
        data, rng = synthetic(), np.random.default_rng(4)
        specs = [s for s in specs_covering_grammar() if not rg.live_reason(s)]
        seen = 0
        for t in (330, 380):
            partial = data["close"].iloc[t] * rng.uniform(0.97, 1.03, len(TICKERS))
            close_today = [*partial, data["spy_close"].iloc[t] * 1.004]
            market = ledger_market(data, t, close_today)
            iex = ledger_market(data, t, close_today, open=1.0, high=999.0, low=0.5, volume=7.0)
            later = {**data, "close": data["close"].copy(), "spy_close": data["spy_close"].copy()}
            later["close"].iloc[t] = partial
            later["spy_close"].iloc[t] = close_today[-1]
            full = ledger_market(later, len(later["close"]) - 1, later["close"].iloc[-1].tolist()
                                 + [later["spy_close"].iloc[-1]])  # fmt: skip
            blocks = rg.Blocks(rg.live_data(full["px"], set(TICKERS), self.cfg))
            for spec in specs:
                got = rg.live_entries(spec, market, self.cfg)
                self.assertEqual(got, rg.live_entries(spec, iex, self.cfg), spec)
                self.assertEqual(got, rg.signals(blocks, spec).get(t, []), spec)
                seen += len(got)
        self.assertGreater(seen, 0)

    def test_control_seed_is_fixed_by_the_spec_hash(self):
        a = rg.ledger_pair(shelf_entry(READY), self.cfg)[1]
        b = rg.ledger_pair(shelf_entry(READY), self.cfg)[1]
        self.assertEqual(a["control_seed"], rg.seed_of(rg.spec_hash(READY)))
        self.assertEqual(a["control_seed"], b["control_seed"])
        data = synthetic()
        market = ledger_market(data, 400, data["close"].iloc[400].tolist()
                               + [data["spy_close"].iloc[400]])  # fmt: skip
        spec = {**READY, "trigger": "rsi2>90"}
        runs = [rg.live_entries(spec, market, self.cfg, a["control_seed"]) for _ in range(3)]
        self.assertEqual(runs[0], runs[1])
        self.assertEqual(runs[0], runs[2])
        sig = rg.signals(rg.Blocks(rg.live_data(market["px"], set(TICKERS), self.cfg)), spec)
        pool = {(t, s) for d, es in sig.items() if d >= 400 - 251 for t, s, _ in es}
        self.assertTrue({(t, s) for t, s, _ in runs[0]} <= pool)

    def test_targets_sell_after_the_hold_and_size_entries_at_5_percent(self):
        data = synthetic()
        market = ledger_market(data, 400, data["close"].iloc[400].tolist()
                               + [data["spy_close"].iloc[400]])  # fmt: skip
        spec = {**READY, "trigger": "rsi2>90"}
        entries = rg.live_entries(spec, market, self.cfg)
        self.assertTrue(entries)
        view = {"shares": {"T00": 10, "T01": 5}, "age": {"T00": 5, "T01": 4},
                "equity": 100_000.0}  # fmt: skip
        target = rg.ledger_targets(spec, view, market, self.cfg)
        close = market["px"]["close"].iloc[-1]
        fresh = {t: int(5_000 / close[t]) for t, _, _ in entries if t != "T01"}
        self.assertEqual(target, {"T01": 5, **fresh})  # T00 left after 5 sessions

    def test_a_shelf_pair_plans_and_fills_in_the_ledger(self):
        from intraday_research import paper_ledger
        from tests.test_paper_ledger import CAL, FakeData, at, frames

        days = CAL.sessions_in_range("2025-06-02", "2026-10-22")
        rng = np.random.default_rng(9)
        walk = 50 * np.exp(np.cumsum(rng.normal(0, 0.02, (len(days), 13)), axis=0))
        close = pd.DataFrame(walk, index=days, columns=[*TICKERS, "SPY"])
        data = FakeData({a: frames(close) for a in ("raw", "split", "all")},
                        close.loc["2026-10-20"].to_dict(), "2026-10-21")  # fmt: skip
        books = rg.ledger_pair(shelf_entry({**READY, "trigger": "rsi2>90"}), self.cfg)
        with tempfile.TemporaryDirectory() as out:
            for b in books:
                paper_ledger.start(out, b, pd.Timestamp("2026-10-20"))
            clock = paper_ledger.clock_at(at("2026-10-21", "15:42"), CAL)
            made = paper_ledger.plan(out, data, CAL, clock, TICKERS, books)
            self.assertEqual(set(made), {b["id"] for b in books})
            self.assertTrue(any(m["orders"] for m in made.values()))
            for m in made.values():
                self.assertTrue(all(o["side"] == "buy" and o["qty"] == int(o["qty"])
                                    for o in m["orders"]))  # fmt: skip
            done = paper_ledger.advance(out, data, CAL, at("2026-10-22", "09:00"), books)
            self.assertEqual({k: len(v) for k, v in done.items()}, {b["id"]: 1 for b in books})
            for b in books:
                self.assertTrue((Path(out) / b["id"] / "2026-10-21" / "fill.json").exists())


if __name__ == "__main__":
    unittest.main()
