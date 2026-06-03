# reverse_engineering

Full UML class diagram extractor for multi-file Java projects.

Extracts both **node metadata** (class/interface names, method signatures,
field definitions, Javadoc descriptions) and **relationships** (Inheritance,
Association, Dependency) from a Java source tree, then merges them into the
project's standard `{nodes, edges}` JSON format.

---

## Pipeline

The extraction runs in two independent stages that are then merged:

```
Java repository
       │
       ├─── Stage 1: Doxygen  (doxygen_extractor.py)
       │         Runs Doxygen → parses XML output
       │         → nodes with methods, params, description
       │
       └─── Stage 2: javalang  (multi_repo_parser.py)
                 Parses .java files in parallel
                 → edges (Inheritance, Association, Dependency)
                    with cross-package type resolution

                         │
                    merge_diagram.py
                         │
                    diagram.json
                  {nodes + edges}
```

Both stages operate independently on the same source directory.
`extract_repo.py` orchestrates the full pipeline end-to-end.

---

## Files

| File | Role |
|------|------|
| `extract_repo.py` | **CLI entry point** — runs the full pipeline on a repo |
| `multi_repo_parser.py` | Stage 2: extracts relationships from Java sources |
| `doxygen_extractor.py` | Stage 1: extracts node metadata via Doxygen |
| `merge_diagram.py` | Merges Doxygen nodes + javalang edges into the final diagram |
| `build_class_code_map.py` | Builds a `FQN → source code` map (for LLM context) |
| `tests/` | Correctness tests with gold edge sets |

---

## Output format

```json
{
  "nodes": [
    {
      "type": "class",
      "name": "com.example.service.PersonService",
      "node_id": "com.example.service.PersonService",
      "methods": ["public findById(long id)", "public save(Person p)"],
      "params": ["private PersonRepository repo"],
      "description": "Service layer for managing Person entities."
    }
  ],
  "edges": [
    {
      "node_id_from": "com.example.service.PersonService",
      "node_id_to": "com.example.entities.Person",
      "description": "Dependency",
      "subdescription": "RETURN_TYPE",
      "label": "function findById"
    }
  ]
}
```

`node_id` is always the fully-qualified class name. Edge `description` is one
of `"Inheritance"`, `"Association"`, `"Dependency"`. Dependency subtypes:
`RETURN_TYPE`, `GENERIC_RETURN_TYPE`, `PARAMETER_TYPE`, `GENERIC_PARAMETER_TYPE`,
`LOCAL_VARIABLE_TYPE`, `GENERIC_LOCAL_VARIABLE_TYPE`, `CONSTRUCTOR_PARAMETER`,
`GENERIC_CONSTRUCTOR_PARAMETER`.

---

## Prerequisites

```bash
# Doxygen (required for Stage 1)
brew install doxygen     # macOS
apt install doxygen      # Ubuntu/Debian

# Python packages
pip install javalang lxml tqdm
```

---

## Usage

### Full pipeline (recommended)

```bash
# Single repository
python reverse_engineering/extract_repo.py \
    --input /path/to/my-java-repo \
    --output my_diagram.json

# Multiple repositories (parallel execution per repo)
python reverse_engineering/extract_repo.py \
    --input /path/to/repos/ \
    --mode multi \
    --output-dir diagrams/
```

### Without Doxygen (edges only)

If Doxygen is not available, use `--skip-doxygen` to get a diagram with
relationships but without method signatures and field descriptions:

```bash
python reverse_engineering/extract_repo.py \
    --input /path/to/my-java-repo \
    --output my_diagram.json \
    --skip-doxygen
```

### Running individual stages

```bash
# Stage 1 only: extract Doxygen node metadata
python reverse_engineering/doxygen_extractor.py \
    --input /path/to/my-java-repo \
    --output hadoop_doxygen_nodes.json

# Stage 2 only: extract javalang relationship edges
python -c "
import sys, json
sys.path.insert(0, 'reverse_engineering')
from multi_repo_parser import parse_repository
diagram = parse_repository('/path/to/my-java-repo')
with open('hadoop_edges.json', 'w') as f:
    json.dump(diagram, f, indent=2)
"

# Merge
python reverse_engineering/merge_diagram.py \
    --nodes  hadoop_doxygen_nodes.json \
    --edges  hadoop_edges.json \
    --output hadoop.json
```

### Build a class-to-source-code map

Useful for providing raw source code as LLM context:

```bash
python reverse_engineering/build_class_code_map.py \
    --input /path/to/my-java-repo \
    --mode single \
    --output class_code_maps/
```

---

## Running the tests

```bash
# Run all correctness tests
python reverse_engineering/tests/run_tests.py

# Run a specific test
python reverse_engineering/tests/run_tests.py --test test_advanced

# Show full edge lists even when tests pass
python reverse_engineering/tests/run_tests.py --verbose

# Compare only dependency edges
python reverse_engineering/tests/run_tests.py --edge-type Dependency
```

### Test cases

| Test | Description |
|------|-------------|
| `test_basic` | Single-package project: associations, generics, nested inner classes |
| `test_advanced` | Multi-package project: cross-package type resolution, cyclic dependencies, generic interfaces |
| `test_complex_generics` | Multi-level generic types: `Map<K, List<V>>` in fields and method signatures |
| `test_complex_generics_interface` | Same as above but using interfaces |

---

## What the javalang stage extracts

- **Inheritance**: `extends` and `implements`.
- **Associations**: fields whose type is a class within the project.
- **Dependencies** (use relationships via method signatures):
  - Method parameter types and their generic arguments.
  - Method return types and their generic arguments.
  - Constructor parameter types and their generic arguments.
  - Local variable types in method bodies and their generic arguments.

Cross-package type resolution uses the project-wide class index plus import
declarations, with support for nested/inner classes.

### Known limitation

Dependencies arising from **static method calls** on utility classes are not
extracted (e.g. `Utils.format(...)` does not produce a dependency on `Utils`).

---

## What the Doxygen stage extracts

- **methods**: list of method signature strings (`"public findById(long id)"`).
- **params**: list of field definition strings (`"private PersonRepository repo"`).
- **description**: first sentence of the class Javadoc comment.

These fields are used by the embedding-based RAG retriever (`src/rag/`) to
build rich per-node text representations for similarity search.
