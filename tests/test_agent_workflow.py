"""Research-boundary and causal-routing regression checks."""

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

import intraday_research.agent_workflow as d
from intraday_research.market_data import digest, write_json


def proposal():
    return {
        "id": "test",
        "agent": "unit-test",
        "rationale": "synthetic validation only",
        "universe_decisions": {
            "liquid_etfs": {"decision": "selected", "reason": "available"},
            "nasdaq_futures": {"decision": "rejected", "reason": "missing data"},
            "sp500_futures": {"decision": "rejected", "reason": "bounded"},
            "stock_events": {"decision": "rejected", "reason": "missing PIT data"},
        },
        "strategies": [
            {
                "id": "trend",
                "universe": "liquid_etfs",
                "family": "trend",
                "symbols": ["SPY", "QQQ"],
                "parameters": [6, 12],
                "mechanism": "persistence",
                "rules": "frozen trend template",
                "failure_conditions": "whipsaw",
                "evidence": "synthetic",
            }
        ],
    }


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.policy = d.read(d.ROOT / "config/discovery_policy.json")
        self.packet = {"measurements": [{"symbol": s, "eligible": True} for s in ["SPY", "QQQ"]]}

    def test_history_covers_existing_catalogues_and_preserves_evidence_limits(self):
        history = d.research_history(self.policy)
        entries = {e["id"]: e for e in history["entries"]}
        for entry, config in [
            ("etf-catalogue", "strategy_catalogue"),
            ("etf-context", "context_catalogue"),
        ]:
            recorded = {
                s["family"]: s["parameters"]
                for s in entries[entry]["strategies"]
                if s.get("role") != "control"
            }
            expected = {
                name: spec["parameters"]
                for name, spec in d.read(d.ROOT / f"config/{config}.json")["families"].items()
            }
            self.assertEqual(recorded, expected)
        self.assertEqual(entries["uso-eia-pilot"]["stage"], "pilot-only")
        self.assertTrue(entries["mnq-designs"]["stage"].startswith("untested"))
        self.assertIsNone(entries["mnq-designs"]["evidence_end"])
        earlier = d.research_history({**self.policy, "holdout_start": "2025-01-01"})
        ids = {e["id"] for e in earlier["entries"]}
        self.assertIn("relative-volume-extension", ids)
        self.assertIn("mnq-designs", ids)
        self.assertNotIn("etf-recent-replay", ids)
        self.assertNotIn("tlt-event-development", ids)
        self.assertNotIn("mes-opening-drift", ids)  # Literature can also use reserved dates.

    def test_invalid_history_fails_before_environment_creation(self):
        original = d.read(d.ROOT / d.RESEARCH_HISTORY)
        for field, value in [
            ("evidence_end", "NaT"),
            ("evidence_end", None),
            ("evidence_end", "2030-01-01"),
            ("finding", " "),
            ("sources", ["docs/../../outside.md"]),
            ("sources", ["docs/nonexistent-research.md"]),
        ]:
            changed = copy.deepcopy(original)
            changed["entries"][0][field] = value
            with (
                self.subTest(field=field, value=value),
                tempfile.TemporaryDirectory() as folder,
                patch.object(d, "read", side_effect=[self.policy, changed]),
                patch.object(d, "validate_policy"),
                patch.object(d, "fingerprints", return_value={}),
                self.assertRaises(ValueError),
            ):
                env = Path(folder) / "environment"
                try:
                    d.initialize(env, "unused.json")
                finally:
                    self.assertFalse(env.exists())

    def test_new_discovery_freezes_history_and_registers_context(self):
        index = pd.date_range("2019-10-01T14:30Z", periods=19, freq="D")
        price = pd.DataFrame(
            100.0, index=index, columns=self.policy["universes"]["liquid_etfs"]["symbols"]
        )
        bars = {key: price for key in ["close", "vwap", "high", "low"]}
        bars["volume"] = price * 10000
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(d, "validate_policy"),
            patch.object(d, "fingerprints", return_value=d.source_hashes(d.SOURCES)),
            patch.object(d, "load_period", return_value=(bars, {})),
        ):
            env = Path(folder) / "environment"
            d.initialize(env, d.ROOT / "config/discovery_policy.json")
            frozen = d.read(env / "research-history.json")
            # Updating the live index must not change an initialized environment's evidence.
            with patch.object(d, "RESEARCH_HISTORY", "does-not-exist.json"):
                packet = d.discover(env)
                d.verify(env)
            self.assertEqual(packet["research_history"], frozen)
            self.assertEqual(packet["as_of"], "2019-10-31")
            self.assertEqual(packet["research_history"]["reviewed_on"], frozen["reviewed_on"])
            self.assertNotEqual(packet["as_of"], frozen["reviewed_on"])
            self.assertIn("research_context", (env / "agent-task.md").read_text())
            with self.assertRaisesRegex(ValueError, "already exists"):
                d.discover(env)
            draft = proposal()
            path = Path(folder) / "proposal.json"
            write_json(path, draft)
            with self.assertRaisesRegex(ValueError, "research_context"):
                d.register(env, path)
            self.assertFalse((env / "batches/test").exists())
            self.assertIn("proposal_rejected", (env / "attempts.jsonl").read_text())
            draft["strategies"][0]["research_context"] = {
                "references": ["etf-catalogue", "etf-context", "etf-recent-replay"],
                "why_next": "Reproduce the fixed rules to check workflow plumbing, not new alpha.",
            }
            write_json(path, draft)
            d.register(env, path)
            registered = d.read(env / "batches/test/registration.json")
            self.assertEqual(
                registered["trials"][0]["spec"]["research_context"],
                draft["strategies"][0]["research_context"],
            )
            self.assertFalse(any(t["blocked"] for t in registered["trials"]))
            write_json(env / "research-history.json", {**frozen, "entries": []})
            with self.assertRaisesRegex(ValueError, "research history changed"):
                d.verify(env)
            write_json(env / "research-history.json", frozen)
            write_json(env / "discovery.json", {**packet, "research_history": {"entries": []}})
            with self.assertRaisesRegex(ValueError, "Discovery evidence changed"):
                d.register(env, path)

    def test_research_context_validation_and_unfamiliar_strategy(self):
        packet = {**self.packet, "research_history": d.research_history(self.policy)}
        refs = ["etf-catalogue", "etf-context", "etf-recent-replay"]
        for context in [
            None,
            "text",
            {"references": refs, "why_next": " "},
            {"references": refs, "why_next": 1},
            {"references": [], "why_next": "Missing directly matching history"},
            {"references": "etf-catalogue", "why_next": "Bad type"},
            {"references": [{}], "why_next": "Bad reference type"},
            {"references": refs + ["invented-id"], "why_next": "Invented citation"},
            {"references": refs + refs, "why_next": "Duplicate citation"},
        ]:
            draft = proposal()
            draft["strategies"][0]["research_context"] = context
            with self.subTest(context=context), self.assertRaises(ValueError):
                d.validate_proposal(draft, self.policy, packet)
        draft = proposal()
        draft["strategies"][0].update(
            family="unfamiliar-mechanism",
            research_context={
                "references": [],
                "why_next": "No directly matching history; review a distinct mechanism first.",
            },
        )
        trials = d.validate_proposal(draft, self.policy, packet)
        self.assertTrue(all("implementation" in t["blocked"] for t in trials))
        # The updated runnable example also keeps all six MNQ variants blocked, not failed.
        example = d.read(d.ROOT / "config/discovery_proposal.json")
        packet["measurements"].append({"symbol": "IWM", "eligible": True})
        trials = d.validate_proposal(example, self.policy, packet)
        self.assertEqual(len(trials), 9)
        self.assertEqual(sum(bool(t["blocked"]) for t in trials), 6)

    def test_recent_year_runs_first_with_separate_accounts_and_visible_failures(self):
        policy = {**self.policy, "replay_order": "newest_year_first"}
        calls = []

        def execute(folder, child_policy, reg):
            calls.append((folder.name, child_policy["evaluation"]))
            if folder.name == "2022":
                raise RuntimeError("year failed")
            write_json(folder / "completion.json", {"status": "COMPLETE"})
            write_json(
                folder / "data_quality.json",
                {"evaluation": [{"expected_sessions": 250, "complete_sessions": 245}]},
            )
            pd.DataFrame([{"candidate": "trend", "net_pnl": -10}]).to_csv(
                folder / "comparison.csv", index=False
            )

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(d, "_evaluate_periods", side_effect=execute),
        ):
            batch = Path(folder)
            d._evaluate(batch, policy, {"multiplicity": 189, "trials": []})
            self.assertEqual([c[0] for c in calls], ["2025", "2024", "2023", "2022", "2020"])
            self.assertTrue(
                all(all(p["start"][:4] == year for p in periods) for year, periods in calls)
            )
            result = d.read(batch / "completion.json")
            self.assertEqual(result["primary_year"], "2025")
            self.assertEqual(result["status"], "INCOMPLETE")
            self.assertIn("year failed", (batch / "report.html").read_text())
            comparison = pd.read_csv(batch / "comparison.csv")
            self.assertEqual(comparison.year.tolist(), [2025, 2024, 2023, 2020])
            self.assertEqual(
                comparison.role.tolist(), ["primary_recent"] + ["older_robustness"] * 3
            )

    def test_proposal_bounds_and_blocked_candidates(self):
        valid = proposal()
        self.assertEqual(len(d.validate_proposal(valid, self.policy, self.packet)), 2)
        for field, value in [
            ("id", "../escape"),
            ("parameters", [6, 12, 3]),
            ("parameters", [float("nan")]),
            ("symbols", ["MNQ"]),
            ("parameters", [True]),
            ("parameters", [7]),
            ("mechanism", ""),
        ]:
            invalid = copy.deepcopy(valid)
            invalid["strategies"][0][field] = value
            with self.assertRaises(ValueError):
                d.validate_proposal(invalid, self.policy, self.packet)
        blocked = copy.deepcopy(valid)
        blocked["universe_decisions"]["liquid_etfs"]["decision"] = "rejected"
        blocked["universe_decisions"]["nasdaq_futures"]["decision"] = "selected"
        blocked["strategies"][0].update(universe="nasdaq_futures", symbols=["MNQ"])
        self.assertTrue(
            all(t["blocked"] for t in d.validate_proposal(blocked, self.policy, self.packet))
        )
        unknown = copy.deepcopy(valid)
        unknown["strategies"][0]["family"] = "new_strategy"
        self.assertIn(
            "implementation", d.validate_proposal(unknown, self.policy, self.packet)[0]["blocked"]
        )

    def test_router_uses_prior_sessions_and_no_trade(self):
        index = pd.DatetimeIndex(
            [
                pd.Timestamp("2020-01-02", tz="UTC") + pd.Timedelta(days=i, hours=15)
                for i in range(7)
            ]
        )
        price = pd.DataFrame(10.0, index=index, columns=["SPY", "QQQ"])
        volume = price.copy() * 0 + np.array([20.0, 10.0])
        bars = {
            "close": price,
            "vwap": price,
            "volume": volume,
            "high": price + 1,
            "low": price - 1,
        }
        signal = price * 0 + 1
        selector = {
            "lookback_sessions": 5,
            "minimum_median_dollar_volume": 150,
            "maximum_selected_symbols": 1,
        }
        routed, _ = d.route(bars, signal, list(price.columns), selector)
        self.assertEqual(routed.iloc[:5].abs().sum().sum(), 0)
        self.assertEqual(routed.iloc[5].to_dict(), {"SPY": 1.0, "QQQ": 0.0})
        changed = {k: v.copy() for k, v in bars.items()}
        changed["volume"].iloc[5:] = [0, 1e12]
        altered, _ = d.route(changed, signal, list(price.columns), selector)
        pd.testing.assert_frame_equal(routed.iloc[:6], altered.iloc[:6])
        selector["minimum_median_dollar_volume"] = 1e15
        self.assertEqual(
            d.route(bars, signal, list(price.columns), selector)[0].abs().sum().sum(), 0
        )

    def test_holdout_manifest_rejected_before_price_loading(self):
        policy = copy.deepcopy(self.policy)
        policy["evaluation"][0]["end"] = "2026-01-01"
        with (
            patch.object(d, "data_folder", return_value=Path("unused")),
            patch.object(d, "read", return_value={"start": "2010-01-01", "end": "2025-12-31"}),
            self.assertRaisesRegex(ValueError, "holdout"),
        ):
            d.validate_policy(policy)
        with (
            patch.object(d, "data_folder", return_value=Path("unused")),
            patch.object(d, "read", return_value={"start": "2010-01-01", "end": "2026-01-01"}),
            self.assertRaisesRegex(ValueError, "exclude holdout"),
        ):
            d.validate_policy(self.policy)

    def test_registry_budget_tampering_and_one_shot(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder)
            (env / "batches").mkdir()
            write_json(env / "discovery.json", self.packet)
            write_json(env / "discovery-receipt.json", {"sha256": digest(env / "discovery.json")})
            write_json(env / "proposal-input.json", proposal())
            policy = {**self.policy, "total_variant_budget": 2}
            with patch.object(d, "verify", return_value=policy):
                d.register(env, env / "proposal-input.json")
                second = proposal()
                second["id"] = "another"
                write_json(env / "proposal-input.json", second)
                with self.assertRaisesRegex(ValueError, "budget exhausted"):
                    d.register(env, env / "proposal-input.json")
                self.assertIn("proposal_rejected", (env / "attempts.jsonl").read_text())
                with (
                    patch.object(d, "_evaluate", side_effect=RuntimeError("deliberate failure")),
                    self.assertRaisesRegex(RuntimeError, "deliberate failure"),
                ):
                    d.run_batch(env, "test")
                with self.assertRaises(FileExistsError):
                    d.run_batch(env, "test")
                batch = env / "batches" / "test"
                record = d.read(batch / "registration.json")
                record["trials"] = []
                write_json(batch / "registration.json", record)
                with self.assertRaisesRegex(ValueError, "proposal changed"):
                    d.run_batch(env, "test")
                write_json(env / "discovery.json", {})
                with self.assertRaisesRegex(ValueError, "evidence changed"):
                    d.register(env, env / "proposal-input.json")

    def test_freeze_detects_policy_and_source_change(self):
        with tempfile.TemporaryDirectory() as folder:
            env = Path(folder)
            write_json(env / "policy.json", self.policy)
            write_json(
                env / "freeze.json",
                {"policy_sha256": digest(env / "policy.json"), "files": {"source": "old"}},
            )
            with (
                patch.object(d, "validate_policy"),
                patch.object(d, "fingerprints", return_value={"source": "new"}),
                self.assertRaisesRegex(ValueError, "source or data changed"),
            ):
                d.verify(env)
            policy = copy.deepcopy(self.policy)
            policy["selector"]["maximum_selected_symbols"] = 99
            write_json(env / "policy.json", policy)
            with self.assertRaisesRegex(ValueError, "policy changed"):
                d.verify(env)

    def test_failed_trial_remains_in_completion_and_report(self):
        index = pd.date_range("2020-01-02T14:30Z", periods=390, freq="min")
        frame = pd.DataFrame(
            100.0, index=index, columns=self.policy["universes"]["liquid_etfs"]["symbols"]
        )
        bars = {k: frame.copy() for k in ["open", "high", "low", "close", "vwap", "volume"]}
        reg = {
            "multiplicity": 171,
            "trials": d.validate_proposal(proposal(), self.policy, self.packet),
        }
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.object(d, "load_period", return_value=(bars, {})),
            patch.object(d, "directions", side_effect=RuntimeError("signal bug")),
        ):
            batch = Path(folder)
            d._evaluate_periods(batch, {**self.policy, "replay_order": "legacy"}, reg)
            self.assertEqual(d.read(batch / "completion.json")["status"], "INCOMPLETE")
            self.assertEqual(len(d.read(batch / "completion.json")["failed_or_invalid"]), 10)
            self.assertIn("signal bug", (batch / "report.html").read_text())
            attempts = [
                json.loads(line) for line in (batch / "attempts.jsonl").read_text().splitlines()
            ]
            self.assertEqual(sum(a["status"] == "started" for a in attempts), 10)


if __name__ == "__main__":
    unittest.main()
