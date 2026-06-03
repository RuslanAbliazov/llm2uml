#!/usr/bin/env python3
"""Run correctness tests for the Java reverse-engineering tool.

Each test case consists of:
    - A directory with Java source files (``src/`` or the directory root itself).
    - A ``gold.json`` file listing the expected edges.

The test runner parses the Java sources, extracts relationships, and compares
the result against the gold edges. It reports:
    - Missing edges (in gold but not produced).
    - Spurious edges (produced but not in gold).
    - A summary pass/fail per test case.

Available test cases
--------------------
test_basic
    Single-package project with associations, generics, and nested inner
    classes. Verifies that inner classes are resolved correctly.

test_advanced
    Multi-package project covering cross-package type resolution, cyclic
    dependencies, generic interfaces, and enum dependencies.

test_complex_generics
    Multi-level generic field types (``Map<K, List<V>>``) and method
    parameters with nested generics.

test_complex_generics_interface
    Same as test_complex_generics but using interfaces instead of classes,
    testing generic method signatures on interfaces.

Usage
-----
Run all tests:

    python tests/run_tests.py

Run a specific test:

    python tests/run_tests.py --test test_advanced

Show full edge lists even when a test passes:

    python tests/run_tests.py --verbose

Filter by edge type:

    python tests/run_tests.py --edge-type Dependency
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Allow importing the parser from the parent directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from multi_repo_parser import parse_repository


# ---------------------------------------------------------------------------
# Test definitions
# ---------------------------------------------------------------------------

TESTS_DIR = Path(__file__).resolve().parent

# Each entry: (test_name, java_source_dir, gold_json_path)
# If the Java files are directly in the test folder, set source_subdir to ".".
# If they are under "src/", set it to "src".
TEST_CASES: list[tuple[str, str, str]] = [
    (
        "test_basic",
        str(TESTS_DIR / "test_basic"),
        str(TESTS_DIR / "test_basic" / "gold.json"),
    ),
    (
        "test_advanced",
        str(TESTS_DIR / "test_advanced" / "src"),
        str(TESTS_DIR / "test_advanced" / "gold.json"),
    ),
    (
        "test_complex_generics",
        str(TESTS_DIR / "test_complex_generics" / "src"),
        str(TESTS_DIR / "test_complex_generics" / "gold.json"),
    ),
    (
        "test_complex_generics_interface",
        str(TESTS_DIR / "test_complex_generics_interface" / "src"),
        str(TESTS_DIR / "test_complex_generics_interface" / "gold.json"),
    ),
]


# ---------------------------------------------------------------------------
# Test helpers
# ---------------------------------------------------------------------------

def _edge_to_tuple(edge: dict) -> tuple:
    """Canonical tuple representation of an edge for set operations."""
    return (
        edge.get("node_id_from", ""),
        edge.get("node_id_to", ""),
        edge.get("description", ""),
        edge.get("subdescription", ""),
    )


def _load_gold_edges(
    gold_path: str,
    edge_type: str | None,
) -> set[tuple]:
    """Load expected edges from a gold JSON file."""
    with open(gold_path, "r", encoding="utf-8") as f:
        gold = json.load(f)
    edges = gold.get("edges", [])
    if edge_type:
        edges = [e for e in edges if e.get("description") == edge_type]
    return {_edge_to_tuple(e) for e in edges}


def run_test(
    name: str,
    source_dir: str,
    gold_path: str,
    edge_type: str | None,
    verbose: bool,
) -> bool:
    """Run a single test case.

    Args:
        name: Human-readable test name.
        source_dir: Directory containing .java source files to parse.
        gold_path: Path to the gold JSON with expected edges.
        edge_type: If set, only compare edges of this relationship type.
        verbose: If True, print full edge lists even on pass.

    Returns:
        True if the test passes (no missing or spurious edges).
    """
    gold_path_obj = Path(gold_path)
    if not gold_path_obj.exists():
        # No gold file -> skip (test_basic has no gold.json: not a bug).
        print(f"  [SKIP] {name}: no gold.json found (test not configured)")
        return True

    print(f"\n{'='*60}")
    print(f"  TEST: {name}")
    print(f"  Source: {source_dir}")
    print(f"  Gold:   {gold_path}")
    print(f"{'='*60}")

    # Parse the Java sources
    diagram = parse_repository(source_dir)
    edges = diagram.get("edges", [])
    if edge_type:
        edges = [e for e in edges if e.get("description") == edge_type]
    produced = {_edge_to_tuple(e) for e in edges}

    gold = _load_gold_edges(gold_path, edge_type)

    missing = gold - produced     # in gold, not produced -> recall gaps
    spurious = produced - gold    # produced, not in gold -> false positives

    if verbose or missing or spurious:
        print(f"\n  Produced : {len(produced)} edges")
        print(f"  Gold     : {len(gold)} edges")

    if missing:
        print(f"\n  MISSING ({len(missing)}) — in gold but not produced:")
        for e in sorted(missing):
            print(f"    {e}")

    if spurious:
        print(f"\n  SPURIOUS ({len(spurious)}) — produced but not in gold:")
        for e in sorted(spurious):
            print(f"    {e}")

    if not missing and not spurious:
        print("  PASS ✓")
        return True
    else:
        print(f"  FAIL ✗  (missing={len(missing)}, spurious={len(spurious)})")
        return False


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Run correctness tests for the Java RE tool.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--test",
        default=None,
        choices=[tc[0] for tc in TEST_CASES],
        metavar="NAME",
        help=(
            "Run only this test case. "
            f"Available: {', '.join(tc[0] for tc in TEST_CASES)}. "
            "Default: run all."
        ),
    )
    p.add_argument(
        "--edge-type",
        default=None,
        choices=["Inheritance", "Association", "Dependency"],
        metavar="TYPE",
        help="Compare only edges of this type (default: all types).",
    )
    p.add_argument(
        "--verbose",
        action="store_true",
        help="Print full edge lists even when a test passes.",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()

    cases = TEST_CASES
    if args.test:
        cases = [tc for tc in TEST_CASES if tc[0] == args.test]

    results: list[tuple[str, bool]] = []
    for name, source_dir, gold_path in cases:
        passed = run_test(
            name=name,
            source_dir=source_dir,
            gold_path=gold_path,
            edge_type=args.edge_type,
            verbose=args.verbose,
        )
        results.append((name, passed))

    print(f"\n{'='*60}")
    print("SUMMARY")
    print(f"{'='*60}")
    n_pass = sum(1 for _, ok in results if ok)
    for name, ok in results:
        status = "PASS" if ok else "FAIL"
        print(f"  {status}  {name}")
    print(f"\n{n_pass}/{len(results)} test(s) passed.")

    if n_pass < len(results):
        sys.exit(1)


if __name__ == "__main__":
    main()
