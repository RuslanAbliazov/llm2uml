#!/usr/bin/env python3
"""Extract a full UML class diagram from a Java repository.

Runs the complete two-stage reverse-engineering pipeline:

  Stage 1 — Doxygen (``doxygen_extractor.py``):
    Runs Doxygen on the Java project and extracts per-class node metadata:
    method signatures, field definitions, and Javadoc descriptions.

  Stage 2 — javalang parser (``multi_repo_parser.py``):
    Parses all ``.java`` files in parallel and extracts structural and
    semantic relationships: Inheritance, Association, Dependency (including
    generic type arguments, method parameters, return types, local variables).

  Merge (``merge_diagram.py``):
    Combines the Doxygen nodes (with methods/params/description) and the
    javalang edges into the final ``{nodes, edges}`` diagram.

Output schema
-------------
::

    {
        "nodes": [
            {
                "type": "class",
                "name": "com.example.PersonService",
                "node_id": "com.example.PersonService",
                "methods": ["public findById(long id)", ...],
                "params": ["private PersonRepository repo"],
                "description": "Service layer for person management."
            }
        ],
        "edges": [
            {
                "node_id_from": "com.example.PersonService",
                "node_id_to": "com.example.entities.Person",
                "description": "Dependency",
                "subdescription": "RETURN_TYPE",
                "label": "function findById"
            }
        ]
    }

This output can be fed directly into the pruning pipeline:
    ``scripts/normalize_diagrams.py`` → ``scripts/run.py``

Prerequisites
-------------
- ``doxygen`` must be on the PATH::

    doxygen --version

- Python packages::

    pip install javalang lxml tqdm

Examples
--------
Parse a single repository (full pipeline):

    python reverse_engineering/extract_repo.py \\
        --input /path/to/my-java-repo \\
        --output diagram.json

Parse multiple repositories:

    python reverse_engineering/extract_repo.py \\
        --input /path/to/repos/ \\
        --mode multi \\
        --output-dir diagrams/

Skip Doxygen (edges only, no method/field metadata):

    python reverse_engineering/extract_repo.py \\
        --input /path/to/my-java-repo \\
        --output diagram.json \\
        --skip-doxygen

Use a custom Doxyfile:

    python reverse_engineering/extract_repo.py \\
        --input /path/to/my-java-repo \\
        --output diagram.json \\
        --doxyfile /path/to/Doxyfile

Override the number of parallel workers for the javalang stage:

    python reverse_engineering/extract_repo.py \\
        --input /path/to/repo \\
        --output diagram.json \\
        --workers 4
"""

from __future__ import annotations

import argparse
import gc
import json
import sys
from pathlib import Path

# Allow running from the reverse_engineering/ directory directly.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from multi_repo_parser import parse_repository
from doxygen_extractor import extract_nodes_from_repo
from merge_diagram import merge, save_diagram


# ---------------------------------------------------------------------------
# Per-repository processing
# ---------------------------------------------------------------------------

def _process_single(
    repo_path: Path,
    output_path: Path,
    workers: int | None,
    skip_doxygen: bool,
    doxyfile: Path | None,
    keep_doxygen_output: bool,
) -> None:
    """Run the full pipeline on one repository and write the diagram JSON."""
    print(f"[INFO] Processing: {repo_path}")

    # Stage 2: javalang relationships (always run)
    print(f"  [javalang] parsing {repo_path.name} ...")
    javalang_diagram = parse_repository(str(repo_path), max_workers=workers)
    n_edges = len(javalang_diagram["edges"])
    print(f"  [javalang] {len(javalang_diagram['nodes'])} classes, {n_edges} edges")

    if skip_doxygen:
        # No Doxygen: output javalang-only diagram (nodes have no methods/params)
        save_diagram(javalang_diagram, output_path)
        print(f"  [OK] (javalang-only) -> {output_path}")
        return

    # Stage 1: Doxygen node metadata
    print(f"  [doxygen] running Doxygen on {repo_path.name} ...")
    doxygen_output_dir = repo_path / "doxygen_docs"
    try:
        doxygen_nodes = extract_nodes_from_repo(
            repo_path=repo_path,
            doxygen_output_dir=doxygen_output_dir,
            doxyfile=doxyfile,
            keep_doxygen_output=keep_doxygen_output,
        )
        print(f"  [doxygen] {len(doxygen_nodes)} nodes extracted")
    except (FileNotFoundError, RuntimeError) as e:
        print(
            f"  [WARN] Doxygen stage failed: {e}\n"
            f"  Falling back to javalang-only output (no methods/params).",
            file=sys.stderr,
        )
        save_diagram(javalang_diagram, output_path)
        print(f"  [OK] (javalang-only fallback) -> {output_path}")
        return

    # Merge
    diagram = merge(doxygen_nodes, javalang_diagram)
    save_diagram(diagram, output_path)
    print(
        f"  [OK] {len(diagram['nodes'])} nodes + {len(diagram['edges'])} edges "
        f"-> {output_path}"
    )


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Extract a full UML class diagram from a Java repository "
            "(Doxygen nodes + javalang edges)."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--input",
        required=True,
        metavar="PATH",
        help=(
            "Path to a Java repository (single mode) or a directory containing "
            "multiple repositories (multi mode)."
        ),
    )
    p.add_argument(
        "--mode",
        choices=["single", "multi"],
        default="single",
        help=(
            "'single' processes one repository; 'multi' processes every "
            "sub-directory of --input as a separate repository. Default: single."
        ),
    )
    p.add_argument(
        "--output",
        default=None,
        metavar="FILE",
        help=(
            "Output JSON file path (single mode). "
            "Defaults to <repo_name>.json in the current directory."
        ),
    )
    p.add_argument(
        "--output-dir",
        default=None,
        metavar="DIR",
        help=(
            "Output directory for diagram files (multi mode). "
            "Each diagram is written as <repo_name>.json. "
            "Defaults to the current directory."
        ),
    )
    p.add_argument(
        "--skip-doxygen",
        action="store_true",
        help=(
            "Skip the Doxygen stage and output a javalang-only diagram "
            "(nodes will lack methods, params, and descriptions). "
            "Use when Doxygen is not available or not needed."
        ),
    )
    p.add_argument(
        "--doxyfile",
        default=None,
        metavar="FILE",
        help=(
            "Path to a custom Doxyfile. A minimal Doxyfile is generated "
            "automatically if not provided."
        ),
    )
    p.add_argument(
        "--keep-doxygen-output",
        action="store_true",
        help=(
            "Do not delete the Doxygen output directory after parsing "
            "(useful for debugging or reusing the XML)."
        ),
    )
    p.add_argument(
        "--workers",
        type=int,
        default=None,
        metavar="N",
        help="Number of parallel worker processes for the javalang stage. "
             "Defaults to CPU count.",
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).resolve()

    if not input_path.exists():
        print(f"[ERROR] Input path does not exist: {input_path}", file=sys.stderr)
        sys.exit(1)
    if not input_path.is_dir():
        print(f"[ERROR] --input must be a directory.", file=sys.stderr)
        sys.exit(1)

    doxyfile = Path(args.doxyfile).resolve() if args.doxyfile else None

    if args.mode == "single":
        output_path = (
            Path(args.output) if args.output
            else Path(f"{input_path.name}.json")
        )
        _process_single(
            repo_path=input_path,
            output_path=output_path,
            workers=args.workers,
            skip_doxygen=args.skip_doxygen,
            doxyfile=doxyfile,
            keep_doxygen_output=args.keep_doxygen_output,
        )

    elif args.mode == "multi":
        output_dir = Path(args.output_dir) if args.output_dir else Path(".")
        output_dir.mkdir(parents=True, exist_ok=True)

        repos = sorted(p for p in input_path.iterdir() if p.is_dir())
        if not repos:
            print(f"[WARN] No sub-directories found in {input_path}", file=sys.stderr)
            return

        for repo in repos:
            output_path = output_dir / f"{repo.name}.json"
            try:
                _process_single(
                    repo_path=repo,
                    output_path=output_path,
                    workers=args.workers,
                    skip_doxygen=args.skip_doxygen,
                    doxyfile=doxyfile,
                    keep_doxygen_output=args.keep_doxygen_output,
                )
            except Exception as e:
                print(f"[ERROR] Failed to process {repo.name}: {e}", file=sys.stderr)
            finally:
                gc.collect()


if __name__ == "__main__":
    main()
