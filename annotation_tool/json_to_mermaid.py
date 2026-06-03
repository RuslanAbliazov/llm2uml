#!/usr/bin/env python3
"""
Convert UML JSON (nodes + edges) to Mermaid classDiagram syntax.

Usage:
    python uml_to_mermaid.py --input input.json
    python uml_to_mermaid.py --input input.json -o output.mmd
    python uml_to_mermaid.py --input input.json --filter Inheritance
"""

import argparse
import json
import re
import sys


def short_name(full_name: str) -> str:
    """Return the last segment of a dotted qualified name."""
    return full_name.split(".")[-1] if full_name else full_name


def sanitize(name: str) -> str:
    """Make a name safe for Mermaid (no dots, spaces, special chars)."""
    return re.sub(r"[^a-zA-Z0-9_]", "_", short_name(name))


def clean_method(method: str) -> str:
    """Strip verbose modifiers and truncate long signatures."""
    method = re.sub(r"^(public|private|protected|package)\s+", "", method.strip())
    method = re.sub(r"\s*throws\s+\S+", "", method)
    return method[:80]


def convert(nodes: list, edges: list, edge_filter: str = None) -> str:
    lines = ["classDiagram"]

    # Build node_id -> sanitized Mermaid name map
    node_map = {n["node_id"]: sanitize(n["node_id"]) for n in nodes}

    # ── Class definitions ────────────────────────────────────────────────────
    for node in nodes:
        name = sanitize(node.get("node_id") or node.get("name", "Unknown"))
        lines.append(f"  class {name} {{")

        ntype = (node.get("type") or "class").lower()
        if ntype == "interface":
            lines.append("    <<interface>>")
        elif ntype == "enum":
            lines.append("    <<enumeration>>")
        elif ntype == "abstract":
            lines.append("    <<abstract>>")

        for method in (node.get("methods") or [])[:5]:
            m = clean_method(method)
            if m:
                lines.append(f"    {m}")

        lines.append("  }")

    # ── Relationships ────────────────────────────────────────────────────────
    seen = set()

    for edge in edges:
        desc = edge.get("description", "")
        sub = edge.get("subdescription", "")

        if edge_filter and desc != edge_filter:
            continue

        from_id = node_map.get(edge["node_id_from"]) or sanitize(edge["node_id_from"])
        to_id = node_map.get(edge["node_id_to"]) or sanitize(edge["node_id_to"])

        if not from_id or not to_id or from_id == to_id:
            continue

        key = (desc, sub, from_id, to_id)
        if key in seen:
            continue
        seen.add(key)

        label = edge.get("label", "")
        label_str = f" : {label[:40]}" if label else ""

        if desc == "Inheritance" and sub == "Extends":
            lines.append(f"  {to_id} <|-- {from_id}")
        elif desc == "Inheritance" and sub == "Implements":
            lines.append(f"  {to_id} <|.. {from_id}")
        elif desc == "Association":
            lines.append(f"  {from_id} --> {to_id}{label_str}")
        elif desc == "Dependency":
            lines.append(f"  {from_id} ..> {to_id}{label_str}")
        else:
            lines.append(f"  {from_id} --> {to_id}{label_str}")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="Convert UML JSON to Mermaid classDiagram")
    parser.add_argument("--input",
                        help="Path to input JSON file",
                        default="debug/observer-pattern/uml.json")
    parser.add_argument("-o", "--output",
                        help="Output .mmd file (default: stdout)")
    parser.add_argument(
        "--filter",
        choices=["Inheritance", "Association", "Dependency"],
        help="Only include edges of this type",
    )
    args = parser.parse_args()

    with open(args.input, encoding="utf-8") as f:
        data = json.load(f)

    nodes = data.get("nodes", [])
    edges = data.get("edges", [])
    print(f"Loaded {len(nodes)} nodes, {len(edges)} edges", file=sys.stderr)

    mermaid = convert(nodes, edges, edge_filter=args.filter)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(mermaid)
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(mermaid)


if __name__ == "__main__":
    main()
