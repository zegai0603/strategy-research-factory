"""Project paths, source snapshots, and the reviewed 2026-09-11 file relocation."""

import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIGRATION = "config/layout-migration.json"
SUPPORT = ["intraday_research/__init__.py", "intraday_research/project.py", MIGRATION]


def checksum(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes(names):
    names = list(names)
    if any(name.startswith("tests/") for name in names):
        names.append("tests/__init__.py")
    return {name: checksum(ROOT / name) for name in dict.fromkeys([*names, *SUPPORT])}


def snapshot_sources(destination, names):
    names = list(names)
    for name in names:
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError(f"Snapshot source must be a project-relative path: {name}")
    hashes = source_hashes(names)
    for name in hashes:
        target = Path(destination) / name
        if not target.resolve().is_relative_to(Path(destination).resolve()):
            raise ValueError(f"Snapshot path leaves its destination: {name}")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    return hashes


def verify_sources(expected, current=None):
    """Check exact bytes, accepting only the recorded source-only relocation pairs.

    Historical identities remain in their original receipts. The returned fingerprints
    identify the actual current files, including the migration record and its helper.
    Configurations, policies, protocols and data never receive a content-change exception.
    """
    migration = json.loads((ROOT / MIGRATION).read_text())
    for name, sha in migration["support_sha256"].items():
        if checksum(ROOT / name) != sha:
            raise ValueError(f"Layout migration support changed: {name}")
    actual = {}
    for name, sha in expected.items():
        record = migration["files"].get(name)
        target = record["path"] if record else name
        path = (ROOT / target).resolve()
        if not path.is_relative_to(ROOT.resolve()):
            raise ValueError(f"Source or data path leaves the project: {name}")
        try:
            digest = checksum(path)
        except OSError as exc:
            raise ValueError(f"Frozen source or data changed: {name}") from exc
        if record:
            allowed = record["after_sha256"] if Path(name).suffix == ".py" else sha
            valid = sha == record["before_sha256"] and digest == allowed
        else:
            valid = digest == sha
        if not valid:
            raise ValueError(f"Frozen source or data changed: {name}")
        actual[target] = digest
    actual.update(source_hashes([]))
    if current is not None and actual != current:
        raise ValueError("Frozen source or data changed: source set differs")
    return actual
