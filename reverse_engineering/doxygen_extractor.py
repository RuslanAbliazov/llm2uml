"""Doxygen-based extractor: node metadata (methods, fields, descriptions).

This module provides the Doxygen step of the two-stage reverse-engineering
pipeline:

1. **This module** — runs Doxygen on a Java project (or reads pre-existing
   Doxygen XML output) and extracts per-class node records enriched with
   method signatures, field definitions, and Javadoc descriptions.

2. **multi_repo_parser.py** — extracts structural relationships
   (Inheritance, Association, Dependency) by parsing Java source directly.

3. **merge_diagram.py** — merges the outputs of steps 1 and 2 into the
   final ``{nodes, edges}`` diagram.

Why Doxygen for node metadata?
--------------------------------
`javalang` sees the raw AST but does not produce clean human-readable
method signatures or attribute definitions. Doxygen parses the same source
with a richer understanding of modifiers, overloads, generics, and Javadoc
comments — giving us ``methods`` and ``params`` fields that are directly
usable by the LLM pruning pipeline and the RAG embedder.

Doxygen is **not** used for relationship extraction: its graph output is
incomplete for cross-file dependencies. That role is filled by
`multi_repo_parser.py`.

Usage (standalone CLI)
----------------------
First, ensure Doxygen is installed::

    doxygen --version

Then run:

    # Step 1: generate Doxygen XML for a single repository
    python reverse_engineering/doxygen_extractor.py \\
        --input /path/to/my-java-repo \\
        --output /path/to/my-java-repo/doxygen_nodes.json

    # Parse pre-existing Doxygen XML (skip running Doxygen)
    python reverse_engineering/doxygen_extractor.py \\
        --xml-dir /path/to/my-java-repo/doxygen_docs/xml \\
        --output /path/to/my-java-repo/doxygen_nodes.json

    # Process multiple repositories
    python reverse_engineering/doxygen_extractor.py \\
        --input /path/to/repos/ \\
        --mode multi \\
        --output-dir /path/to/doxygen_nodes/

Output format
-------------
A JSON file with a single ``"nodes"`` key::

    {
        "nodes": [
            {
                "type": "class",
                "name": "com.example.PersonService",
                "node_id": "com.example.PersonService",
                "methods": ["public findById(long id)", "public save(Person p)"],
                "params": ["private PersonRepository repo"],
                "description": "Service layer for person management."
            },
            ...
        ]
    }

This file is consumed by ``merge_diagram.py`` to attach these node records
to the edges extracted by ``multi_repo_parser.py``.
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from lxml import etree
from tqdm import tqdm


# ---------------------------------------------------------------------------
# Doxyfile template
# ---------------------------------------------------------------------------

# Minimal Doxyfile settings: extract everything, produce only XML output.
_DOXYFILE_TEMPLATE = """\
PROJECT_NAME           = "Project"
OUTPUT_DIRECTORY       = {output_dir}
INPUT                  = {input_dir}
RECURSIVE              = YES
EXTRACT_ALL            = YES
EXTRACT_PRIVATE        = YES
EXTRACT_PACKAGE        = YES
EXTRACT_STATIC         = YES
EXTRACT_LOCAL_CLASSES  = YES
JAVADOC_AUTOBRIEF      = YES
OPTIMIZE_OUTPUT_JAVA   = YES
GENERATE_HTML          = NO
GENERATE_LATEX         = NO
GENERATE_XML           = YES
XML_OUTPUT             = xml
QUIET                  = YES
WARNINGS               = NO
"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _normalize_name(name: str) -> tuple[str, str]:
    """Strip C++-style ``::`` separators and template args from a compound name.

    Returns ``(base_name, template_args)`` where ``base_name`` uses ``.``
    as separator and ``template_args`` is the generic suffix (or empty string).

    Examples::
        "com::example::Foo" -> ("com.example.Foo", "")
        "com.example.Foo< T >" -> ("com.example.Foo", "< T >")
    """
    if not name:
        return "", ""
    name = name.replace("::", ".").strip()
    idx = name.find("<")
    if idx == -1:
        return name, ""
    return name[:idx].strip(), name[idx:].strip()


def _clear_elem(elem: etree._Element) -> None:
    """Free memory: clear element and all preceding siblings."""
    elem.clear()
    while elem.getprevious() is not None:
        del elem.getparent()[0]


def _iter_xml_files(xml_dir: Path):
    """Yield non-empty, non-index XML files in the Doxygen XML directory."""
    for f in xml_dir.iterdir():
        if f.suffix == ".xml" and f.name != "index.xml" and f.stat().st_size > 0:
            yield f


# ---------------------------------------------------------------------------
# Doxygen XML parsing
# ---------------------------------------------------------------------------

def _collect_class_index(xml_dir: Path) -> dict[str, str]:
    """Build a ``refid -> class_name`` lookup from all Doxygen XML files.

    Used during edge extraction (not needed for pure node extraction but kept
    for completeness and potential future use).
    """
    class_index: dict[str, str] = {}
    for xml_file in _iter_xml_files(xml_dir):
        for _, elem in etree.iterparse(str(xml_file), events=("end",), recover=True):
            if elem.tag != "compounddef":
                continue
            if elem.attrib.get("language") != "Java":
                _clear_elem(elem)
                continue
            if elem.attrib.get("kind") not in {"class", "interface", "enum"}:
                _clear_elem(elem)
                continue
            refid = elem.attrib.get("id")
            compound_name = elem.findtext("compoundname", default="")
            class_name, _ = _normalize_name(compound_name)
            if refid and class_name:
                class_index[refid] = class_name
            _clear_elem(elem)
    return class_index


def extract_nodes_from_xml(xml_dir: Path) -> list[dict[str, Any]]:
    """Parse Doxygen XML output and extract per-class node records.

    Each node record contains:
        - ``type``: "class", "interface", or "enum"
        - ``name`` / ``node_id``: fully-qualified class name (``::`` → ``.``)
        - ``methods``: list of method signature strings
        - ``params``: list of field definition strings
        - ``description``: first Javadoc sentence (or empty string)

    Args:
        xml_dir: Path to Doxygen's ``xml/`` output directory.

    Returns:
        List of node dicts. Classes without a package (no ``.`` in the name)
        are excluded (typically generated by Doxygen for files, not classes).
    """
    nodes: list[dict[str, Any]] = []
    seen_names: set[str] = set()

    for xml_file in _iter_xml_files(xml_dir):
        for _, elem in etree.iterparse(str(xml_file), events=("end",), recover=True):
            if elem.tag != "compounddef":
                continue
            if elem.attrib.get("language") != "Java":
                _clear_elem(elem)
                continue
            kind = elem.attrib.get("kind")
            if kind not in {"class", "interface", "enum"}:
                _clear_elem(elem)
                continue

            compound_name = elem.findtext("compoundname", default="")
            class_name, _ = _normalize_name(compound_name)
            class_name = class_name.strip()

            # Skip: no name, no package, or already seen
            if not class_name or "." not in class_name or class_name in seen_names:
                _clear_elem(elem)
                continue
            seen_names.add(class_name)

            # Description: first brief/detailed description sentence
            description = _extract_description(elem)

            # Methods and fields
            methods: list[str] = []
            params: list[str] = []
            for section in elem.iter("sectiondef"):
                sk = section.attrib.get("kind", "")
                if "func" in sk:
                    for memberdef in section:
                        name = memberdef.findtext("name", default="")
                        args = memberdef.findtext("argsstring", default="")
                        # prefix: visibility modifier(s) from the section kind
                        prefix = " ".join(
                            p for p in sk.replace("-func", "").split("-") if p
                        )
                        methods.append(f"{prefix} {name}{args}".strip())
                elif "attrib" in sk:
                    for memberdef in section:
                        definition = memberdef.findtext("definition", default="")
                        if definition:
                            # Shorten the type: keep only the short class name
                            parts = definition.split(" ")
                            parts[-1] = parts[-1].split(".")[-1]
                            prefix = " ".join(
                                p for p in sk.replace("-attrib", "").split("-") if p
                            )
                            params.append(
                                f"{prefix} {' '.join(parts)}".strip()
                            )

            nodes.append({
                "type": kind,
                "name": class_name,
                "node_id": class_name,
                "methods": methods,
                "params": params,
                "description": description,
            })
            _clear_elem(elem)

    return nodes


def _extract_description(elem: etree._Element) -> str:
    """Extract the first meaningful description sentence from a compounddef."""
    for tag in ("briefdescription", "detaileddescription"):
        section = elem.find(tag)
        if section is None:
            continue
        # Collect all text nodes recursively
        text = "".join(section.itertext()).strip()
        if text:
            # Return only the first sentence
            first = text.split(".")[0].strip()
            return first if first else text[:200]
    return ""


# ---------------------------------------------------------------------------
# Doxygen runner
# ---------------------------------------------------------------------------

def run_doxygen(
    input_dir: Path,
    output_dir: Path,
    doxyfile_path: Path | None = None,
) -> Path:
    """Run Doxygen on ``input_dir`` and return the path to the XML output.

    Args:
        input_dir: Root of the Java project to document.
        output_dir: Directory where Doxygen writes its output.
        doxyfile_path: Optional path to an existing Doxyfile. If not provided,
            a minimal Doxyfile is generated in a temp directory.

    Returns:
        Path to the ``xml/`` directory inside ``output_dir``.

    Raises:
        FileNotFoundError: If the ``doxygen`` executable is not on PATH.
        RuntimeError: If Doxygen exits with a non-zero return code.
    """
    if shutil.which("doxygen") is None:
        raise FileNotFoundError(
            "Doxygen executable not found on PATH. "
            "Install it with: apt install doxygen  or  brew install doxygen"
        )

    output_dir.mkdir(parents=True, exist_ok=True)

    if doxyfile_path is None:
        # Write a minimal Doxyfile to a temp file
        tmp_fd, tmp_path = tempfile.mkstemp(suffix=".Doxyfile", text=True)
        try:
            with os.fdopen(tmp_fd, "w") as f:
                f.write(_DOXYFILE_TEMPLATE.format(
                    input_dir=str(input_dir.resolve()),
                    output_dir=str(output_dir.resolve()),
                ))
            doxyfile_path = Path(tmp_path)
            result = subprocess.run(
                ["doxygen", str(doxyfile_path)],
                capture_output=True,
                text=True,
                cwd=str(input_dir),
            )
        finally:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
    else:
        result = subprocess.run(
            ["doxygen", str(doxyfile_path)],
            capture_output=True,
            text=True,
            cwd=str(input_dir),
        )

    if result.returncode != 0:
        msg = result.stderr[:500] if result.stderr else "(no stderr)"
        raise RuntimeError(
            f"Doxygen failed with return code {result.returncode}.\n{msg}"
        )

    xml_dir = output_dir / "xml"
    if not xml_dir.exists():
        raise RuntimeError(
            f"Doxygen ran successfully but no XML output found at {xml_dir}. "
            "Check that GENERATE_XML = YES in your Doxyfile."
        )
    return xml_dir


# ---------------------------------------------------------------------------
# High-level API
# ---------------------------------------------------------------------------

def extract_nodes_from_repo(
    repo_path: Path,
    doxygen_output_dir: Path | None = None,
    doxyfile: Path | None = None,
    keep_doxygen_output: bool = False,
) -> list[dict[str, Any]]:
    """Extract node metadata from a Java repository using Doxygen.

    Runs Doxygen on ``repo_path`` (or reuses existing XML if present), then
    parses the XML output to extract class/interface nodes with methods,
    fields, and descriptions.

    Args:
        repo_path: Root of the Java project.
        doxygen_output_dir: Where to write Doxygen's output. Defaults to
            ``<repo_path>/doxygen_docs/``.
        doxyfile: Optional path to a custom Doxyfile. A minimal one is
            generated automatically if not provided.
        keep_doxygen_output: If True, do not delete the Doxygen output
            directory after parsing.

    Returns:
        List of node dicts with ``type``, ``name``, ``node_id``, ``methods``,
        ``params``, ``description``.
    """
    if doxygen_output_dir is None:
        doxygen_output_dir = repo_path / "doxygen_docs"

    xml_dir = doxygen_output_dir / "xml"
    if not xml_dir.exists():
        # Run Doxygen to produce XML
        run_doxygen(repo_path, doxygen_output_dir, doxyfile_path=doxyfile)

    nodes = extract_nodes_from_xml(xml_dir)

    if not keep_doxygen_output:
        shutil.rmtree(doxygen_output_dir, ignore_errors=True)

    return nodes


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Extract class/interface node metadata from a Java project using Doxygen.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    source_group = p.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--input",
        metavar="PATH",
        help=(
            "Path to a Java repository (runs Doxygen) or a directory of "
            "repositories when --mode multi is used."
        ),
    )
    source_group.add_argument(
        "--xml-dir",
        metavar="DIR",
        help=(
            "Path to a pre-existing Doxygen XML output directory "
            "(skips running Doxygen)."
        ),
    )
    p.add_argument(
        "--mode",
        choices=["single", "multi"],
        default="single",
        help=(
            "Processing mode (only with --input): 'single' processes one "
            "repository; 'multi' processes every sub-directory. Default: single."
        ),
    )
    p.add_argument(
        "--output",
        default=None,
        metavar="FILE",
        help=(
            "Output JSON file (single mode or --xml-dir). "
            "Defaults to <repo_name>_doxygen_nodes.json in the current directory."
        ),
    )
    p.add_argument(
        "--output-dir",
        default=None,
        metavar="DIR",
        help=(
            "Output directory for multi mode. Each repo produces "
            "<repo_name>_doxygen_nodes.json there. Defaults to current directory."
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
        "--doxygen-output-dir",
        default=None,
        metavar="DIR",
        help=(
            "Where to place Doxygen's raw output. Defaults to "
            "<repo>/doxygen_docs/. Cleaned up after parsing unless "
            "--keep-doxygen-output is set."
        ),
    )
    p.add_argument(
        "--keep-doxygen-output",
        action="store_true",
        help="Do not delete the Doxygen output directory after parsing.",
    )
    return p.parse_args()


def _write_nodes(nodes: list[dict[str, Any]], output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump({"nodes": nodes}, f, indent=2, ensure_ascii=False)


def main() -> None:
    args = parse_args()

    # --- pre-parsed XML directory mode ---
    if args.xml_dir:
        xml_dir = Path(args.xml_dir)
        if not xml_dir.exists():
            print(f"[ERROR] XML directory not found: {xml_dir}", file=sys.stderr)
            sys.exit(1)
        nodes = extract_nodes_from_xml(xml_dir)
        output_path = (
            Path(args.output) if args.output
            else Path(f"{xml_dir.parent.parent.name}_doxygen_nodes.json")
        )
        _write_nodes(nodes, output_path)
        print(f"[OK] {len(nodes)} nodes -> {output_path}")
        return

    # --- source directory mode ---
    input_path = Path(args.input).resolve()
    if not input_path.exists():
        print(f"[ERROR] Input path does not exist: {input_path}", file=sys.stderr)
        sys.exit(1)

    doxyfile = Path(args.doxyfile).resolve() if args.doxyfile else None

    if args.mode == "single":
        dox_out = (
            Path(args.doxygen_output_dir) if args.doxygen_output_dir
            else input_path / "doxygen_docs"
        )
        output_path = (
            Path(args.output) if args.output
            else Path(f"{input_path.name}_doxygen_nodes.json")
        )
        try:
            nodes = extract_nodes_from_repo(
                input_path, dox_out, doxyfile,
                keep_doxygen_output=args.keep_doxygen_output,
            )
        except (FileNotFoundError, RuntimeError) as e:
            print(f"[ERROR] {e}", file=sys.stderr)
            sys.exit(1)
        _write_nodes(nodes, output_path)
        print(f"[OK] {input_path.name}: {len(nodes)} nodes -> {output_path}")

    elif args.mode == "multi":
        output_dir = Path(args.output_dir) if args.output_dir else Path(".")
        output_dir.mkdir(parents=True, exist_ok=True)

        repos = sorted(p for p in input_path.iterdir() if p.is_dir())
        if not repos:
            print(f"[WARN] No sub-directories found in {input_path}", file=sys.stderr)
            return

        for repo in tqdm(repos, desc="Extracting Doxygen nodes"):
            dox_out = (
                Path(args.doxygen_output_dir) / repo.name
                if args.doxygen_output_dir
                else repo / "doxygen_docs"
            )
            output_path = output_dir / f"{repo.name}_doxygen_nodes.json"
            try:
                nodes = extract_nodes_from_repo(
                    repo, dox_out, doxyfile,
                    keep_doxygen_output=args.keep_doxygen_output,
                )
                _write_nodes(nodes, output_path)
                print(f"[OK] {repo.name}: {len(nodes)} nodes -> {output_path}")
            except (FileNotFoundError, RuntimeError) as e:
                print(f"[ERROR] {repo.name}: {e}", file=sys.stderr)
            finally:
                gc.collect()


if __name__ == "__main__":
    main()
