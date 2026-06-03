"""
filter_graph.py
---------------
Filter a graph JSON by metric thresholds on nodes.
Edges referencing removed nodes are automatically dropped.

Expected JSON structure:
{
  "nodes": [
    { "id": "n1", "metrics": { "pagerank": 0.42, "betweenness": 0.15, ... } },
    ...
  ],
  "edges": [
    { "source": "n1", "target": "n2", ... },
    ...
  ]
}

Usage examples:
  python filter_graph.py graph.json --pagerank 0.1 --betweenness 0.05
  python filter_graph.py graph.json --pagerank 0.2
  python filter_graph.py graph.json --betweenness 0.1 --output filtered.json
"""

import json
import argparse
import sys
from pathlib import Path


def filter_graph(data: dict, thresholds: dict) -> dict:
    """
    Keep nodes that meet ALL specified metric thresholds.
    Remove edges where at least one endpoint node was removed.

    Args:
        data:       dict with 'nodes' and 'edges' lists
        thresholds: e.g. {'pagerank': 0.1, 'betweenness': 0.05}

    Returns:
        Filtered dict with surviving nodes and edges.
    """
    original_nodes = data.get("nodes", [])
    original_edges = data.get("edges", [])

    # --- Filter nodes ---
    surviving_nodes = []
    for node in original_nodes:
        metrics = node.get("metrics", {})
        passes = all(
            metrics.get(metric, 0) >= threshold
            for metric, threshold in thresholds.items()
        )
        if passes:
            surviving_nodes.append(node)

    surviving_ids = {node["id"] for node in surviving_nodes}

    # --- Filter edges (remove if either endpoint was dropped) ---
    surviving_edges = [
        edge for edge in original_edges
        if edge.get("source") in surviving_ids and edge.get("target") in surviving_ids
    ]

    # --- Stats ---
    print(f"Nodes : {len(original_nodes):>6} → {len(surviving_nodes)} kept "
          f"({len(original_nodes) - len(surviving_nodes)} removed)")
    print(f"Edges : {len(original_edges):>6} → {len(surviving_edges)} kept "
          f"({len(original_edges) - len(surviving_edges)} removed)")

    return {**data, "nodes": surviving_nodes, "edges": surviving_edges}


def main():
    parser = argparse.ArgumentParser(
        description="Filter graph JSON nodes by metric thresholds; "
                    "dangling edges are removed automatically."
    )
    parser.add_argument("input", help="Path to input JSON file")
    parser.add_argument("--output", "-o", default=None,
                        help="Output file path (default: <input>_filtered.json)")
    parser.add_argument("--pagerank", type=float, default=None,
                        help="Minimum pagerank threshold")
    parser.add_argument("--betweenness", type=float, default=None,
                        help="Minimum betweenness threshold")
    # Generic escape hatch: --metric name=value
    parser.add_argument("--metric", nargs=2, action="append",
                        metavar=("NAME", "VALUE"),
                        help="Any extra metric threshold, e.g. --metric degree 3")

    args = parser.parse_args()

    # Build thresholds dict
    thresholds = {}
    if args.pagerank is not None:
        thresholds["pagerank"] = args.pagerank
    if args.betweenness is not None:
        thresholds["betweenness"] = args.betweenness
    if args.metric:
        for name, value in args.metric:
            thresholds[name] = float(value)

    if not thresholds:
        print("No thresholds specified — nothing to filter. Exiting.", file=sys.stderr)
        sys.exit(1)

    print(f"Thresholds: {thresholds}")

    # Load
    input_path = Path(args.input)
    with input_path.open() as f:
        data = json.load(f)

    # Filter
    result = filter_graph(data, thresholds)

    # Save
    output_path = Path(args.output) if args.output else \
        input_path.with_stem(input_path.stem + "_filtered")
    with output_path.open("w") as f:
        json.dump(result, f, indent=2)

    print(f"Saved → {output_path}")


if __name__ == "__main__":
    main()