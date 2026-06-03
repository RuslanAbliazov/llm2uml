"""Merge Doxygen node metadata with javalang relationship edges.

This is the final assembly step of the two-stage reverse-engineering pipeline:

1. ``doxygen_extractor.py`` → per-class nodes with ``methods``, ``params``,
   ``description``.
2. ``multi_repo_parser.py``  → structural and semantic ``edges``.
3. **This module**           → merge into a single ``{nodes, edges}`` diagram.

Merge strategy
--------------
The Doxygen extractor and the javalang parser use the same naming convention
for Java classes (fully-qualified names with ``.`` as separator), so the join
key is simply the ``node_id`` / ``name`` field.

- Nodes: taken from the Doxygen output (they carry ``methods``, ``params``,
  ``description``). If a class appears in the javalang parser but not in the
  Doxygen output (e.g. because Doxygen skipped it), a minimal stub node is
  created so that the edges remain connected.
- Edges: taken entirely from the javalang parser output.

Output schema (same as ``uml_with_methods/*.json``)
----------------------------------------------------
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
            },
            ...
        ],
        "edges": [
            {
                "node_id_from": "...",
                "node_id_to": "...",
                "description": "Dependency",
                "subdescription": "RETURN_TYPE",
                "label": "function findById"
            },
            ...
        ]
    }

Usage (CLI)
-----------
    python reverse_engineering/merge_diagram.py \\
        --nodes  hadoop_doxygen_nodes.json \\
        --edges  hadoop_edges.json \\
        --output hadoop_full_diagram.json

    # Keep only edges whose both endpoints appear in the Doxygen node list
    python reverse_engineering/merge_diagram.py \\
        --nodes  hadoop_doxygen_nodes.json \\
        --edges  hadoop_edges.json \\
        --output hadoop_full_diagram.json \\
        --strict-nodes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Core merge logic
# ---------------------------------------------------------------------------

def merge(
    doxygen_nodes: list[dict[str, Any]],
    javalang_edges_diagram: dict[str, Any],
    strict_nodes: bool = False,
) -> dict[str, Any]:
    """Merge Doxygen node metadata with javalang relationship edges.

    Args:
        doxygen_nodes: List of node dicts from ``doxygen_extractor.py``
            (must contain ``node_id``).
        javalang_edges_diagram: The ``{nodes, edges}`` dict returned by
            ``multi_repo_parser.parse_repository()``. The ``nodes`` field is
            used only when creating stub nodes for classes that Doxygen missed.
        strict_nodes: If True, only include edges whose *both* endpoints exist
            in the Doxygen node set. If False (default), stub nodes are created
            for missing endpoints so that the graph stays connected.

    Returns:
        ``{"nodes": [...], "edges": [...]}`` ready for the pruning pipeline.
    """
    # Build a node_id -> node dict from Doxygen output
    node_by_id: dict[str, dict[str, Any]] = {
        n["node_id"]: n for n in doxygen_nodes if n.get("node_id")
    }

    edges = javalang_edges_diagram.get("edges", [])
    javalang_nodes = javalang_edges_diagram.get("nodes", [])

    if strict_nodes:
        # Only keep edges where both endpoints are in the Doxygen set
        known = set(node_by_id)
        edges = [
            e for e in edges
            if e.get("node_id_from") in known and e.get("node_id_to") in known
        ]
    else:
        # Create minimal stub nodes for any endpoint missing from Doxygen
        # (preserves graph connectivity)
        javalang_node_map = {n["node_id"]: n for n in javalang_nodes if n.get("node_id")}
        endpoints: set[str] = set()
        for e in edges:
            if e.get("node_id_from"):
                endpoints.add(e["node_id_from"])
            if e.get("node_id_to"):
                endpoints.add(e["node_id_to"])
        for nid in endpoints:
            if nid not in node_by_id:
                jn = javalang_node_map.get(nid, {})
                node_by_id[nid] = {
                    "type": jn.get("type", "class"),
                    "name": nid,
                    "node_id": nid,
                    "methods": [],
                    "params": [],
                    "description": "",
                }

    return {
        "nodes": list(node_by_id.values()),
        "edges": edges,
    }


# ---------------------------------------------------------------------------
# File-level convenience functions
# ---------------------------------------------------------------------------

def load_doxygen_nodes(path: str | Path) -> list[dict[str, Any]]:
    """Load Doxygen node output from a JSON file produced by
    ``doxygen_extractor.py``.
    """
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "nodes" not in data:
        raise ValueError(f"Expected a dict with 'nodes' key, got: {list(data.keys())}")
    return data["nodes"]


def load_javalang_diagram(path: str | Path) -> dict[str, Any]:
    """Load a javalang parser output (``{nodes, edges}``) from a JSON file."""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if "edges" not in data:
        raise ValueError(f"Expected a dict with 'edges' key, got: {list(data.keys())}")
    return data


def save_diagram(diagram: dict[str, Any], path: str | Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(diagram, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=(
            "Merge Doxygen node metadata (methods, fields, descriptions) "
            "with javalang relationship edges into a single UML diagram JSON."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument(
        "--nodes",
        required=True,
        metavar="FILE",
        help=(
            "JSON file produced by doxygen_extractor.py containing "
            "{\"nodes\": [...]} with methods, params, description."
        ),
    )
    p.add_argument(
        "--edges",
        required=True,
        metavar="FILE",
        help=(
            "JSON file produced by multi_repo_parser.py containing "
            "{\"nodes\": [...], \"edges\": [...]} with relationship edges."
        ),
    )
    p.add_argument(
        "--output",
        required=True,
        metavar="FILE",
        help="Output path for the merged UML diagram JSON.",
    )
    p.add_argument(
        "--strict-nodes",
        action="store_true",
        help=(
            "Drop edges whose endpoints are absent from the Doxygen node set "
            "(default: create stub nodes for missing endpoints)."
        ),
    )
    return p.parse_args()


def main() -> None:
    args = parse_args()

    nodes_path = Path(args.nodes)
    edges_path = Path(args.edges)
    output_path = Path(args.output)

    if not nodes_path.exists():
        print(f"[ERROR] Nodes file not found: {nodes_path}", file=sys.stderr)
        sys.exit(1)
    if not edges_path.exists():
        print(f"[ERROR] Edges file not found: {edges_path}", file=sys.stderr)
        sys.exit(1)

    doxygen_nodes = load_doxygen_nodes(nodes_path)
    javalang_diagram = load_javalang_diagram(edges_path)

    diagram = merge(
        doxygen_nodes=doxygen_nodes,
        javalang_edges_diagram=javalang_diagram,
        strict_nodes=args.strict_nodes,
    )

    save_diagram(diagram, output_path)
    print(
        f"[OK] Merged {len(diagram['nodes'])} nodes + {len(diagram['edges'])} edges "
        f"-> {output_path}"
    )


if __name__ == "__main__":
    main()
