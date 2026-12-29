"""Source relocation preserves exact integrity checks and complete nested snapshots."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from intraday_research import project


class ProjectChecks(unittest.TestCase):
    def test_exact_migration_pairs_and_source_set(self):
        receipt = json.loads((project.ROOT / project.MIGRATION).read_text())
        record = receipt["files"]["engine.py"]
        expected = {"engine.py": record["before_sha256"]}
        current = project.source_hashes([record["path"]])
        self.assertEqual(project.verify_sources(expected, current), current)
        with self.assertRaises(ValueError):
            project.verify_sources({"engine.py": "unregistered-version"})
        with self.assertRaisesRegex(ValueError, "source set"):
            project.verify_sources(expected, current | {"missing-source.py": "missing"})
        checksum = project.checksum
        with (
            patch.object(
                project,
                "checksum",
                side_effect=lambda p: (
                    "changed" if Path(p) == project.ROOT / record["path"] else checksum(p)
                ),
            ),
            self.assertRaisesRegex(ValueError, "Frozen source"),
        ):
            project.verify_sources(expected)

    def test_data_and_configuration_never_accept_changed_content(self):
        receipt = json.loads((project.ROOT / project.MIGRATION).read_text())
        record = receipt["files"]["catalogue_plan.json"]
        checksum = project.checksum
        with (
            patch.object(
                project,
                "checksum",
                side_effect=lambda p: (
                    "changed" if Path(p) == project.ROOT / record["path"] else checksum(p)
                ),
            ),
            self.assertRaises(ValueError),
        ):
            project.verify_sources({"catalogue_plan.json": record["before_sha256"]})
        path = str(project.ROOT / "data/sample/manifest.json")
        with self.assertRaises(ValueError):
            project.verify_sources({path: "changed"})

    def test_snapshots_include_package_support_and_reject_path_escape(self):
        names = ["intraday_research/backtest.py", "tests/test_backtest.py"]
        with tempfile.TemporaryDirectory() as folder:
            hashes = project.snapshot_sources(folder, names)
            self.assertTrue(set(project.SUPPORT + ["tests/__init__.py"]).issubset(hashes))
            for name, sha in hashes.items():
                self.assertEqual(project.checksum(Path(folder) / name), sha)
            for name in ["../README.md", str(project.ROOT / "README.md")]:
                with self.assertRaisesRegex(ValueError, "project-relative"):
                    project.snapshot_sources(folder, [name])


if __name__ == "__main__":
    unittest.main()
