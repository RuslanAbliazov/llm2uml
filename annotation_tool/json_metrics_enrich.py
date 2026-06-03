#!/usr/bin/env python3
"""
Convert UML JSON to a NetworkX graph, compute node metrics
(in-degree, out-degree, PageRank, betweenness centrality),
and dump an enriched JSON with metrics stored on each node.

Usage:
    python uml_to_graph.py --input input.json
    python uml_to_graph.py --input input.json -o enriched.json
"""

import argparse
import json
import sys
from typing import Any

import networkx as nx


def build_graph(nodes: list, edges: list) -> nx.DiGraph:
    G = nx.DiGraph()

    for node in nodes:
        nid = node["node_id"]
        G.add_node(nid, **{k: v for k, v in node.items() if k != "node_id"})

    for edge in edges:
        src = edge["node_id_from"]
        dst = edge["node_id_to"]
        if src == dst:
            continue
        # Keep all edge attributes
        attrs = {k: v for k, v in edge.items() if k not in ("node_id_from", "node_id_to")}
        # Multiple edges between same pair are allowed (different types)
        if G.has_edge(src, dst):
            # Store as list if multiple edges exist
            existing = G[src][dst].get("_relations", [G[src][dst].copy()])
            existing.append(attrs)
            G[src][dst]["_relations"] = existing
        else:
            G.add_edge(src, dst, **attrs)

    return G


def compute_metrics(G: nx.DiGraph) -> dict:
    print("Computing degree...", file=sys.stderr)
    in_degree: dict[Any, int] = dict(G.in_degree())
    out_degree: dict[Any, int] = dict(G.out_degree())

    print("Computing PageRank...", file=sys.stderr)
    pagerank = nx.pagerank(G, alpha=0.85)

    print("Computing betweenness...", file=sys.stderr)
    betweenness = nx.betweenness_centrality(G, normalized=True)

    return {
        node: {
            "in_degree": in_degree[node],
            "out_degree": out_degree[node],
            "pagerank": round(pagerank[node], 8),
            "betweenness": round(betweenness[node], 8),
        }
        for node in G.nodes()
    }


def enrich_and_dump(original: dict, metrics: dict) -> dict:
    enriched_nodes = []
    for node in original.get("nodes", []):
        nid = node["node_id"]
        enriched = dict(node)
        enriched["metrics"] = metrics.get(nid, {
            "in_degree": 0,
            "out_degree": 0,
            "pagerank": 0.0,
            "betweenness": 0.0,
        })
        enriched_nodes.append(enriched)

    return {
        "nodes": enriched_nodes,
        "edges": original["edges"]
    }


def main():
    parser = argparse.ArgumentParser(
        description="Enrich UML JSON nodes with NetworkX graph metrics"
    )
    parser.add_argument("--input",
                        help="Path to input JSON file",
                        default="debug/observer-pattern/uml.json")
    parser.add_argument("-o", "--output", help="Output JSON file (default: stdout)")
    args = parser.parse_args()

    with open(args.input, encoding="utf-8") as f:
        data = json.load(f)

    nodes = data.get("nodes", [])
    edges = data.get("edges", [])
    print(f"Loaded {len(nodes)} nodes, {len(edges)} edges", file=sys.stderr)

    G = build_graph(nodes, edges)
    print(f"Graph: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges", file=sys.stderr)

    metrics = compute_metrics(G)
    result = enrich_and_dump(data, metrics)

    out_str = json.dumps(result, indent=2, ensure_ascii=False)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(out_str)
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(out_str)


if __name__ == "__main__":
    main()
