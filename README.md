# llm2uml

**Automatic Reverse Engineering of UML Class Diagrams using Large Language Models**

This repository accompanies the bachelor's thesis (SPbU, 2026):
*"Automatic reverse engineering of UML diagrams using large language models"*
by Ruslan Ablyazov.

---

## Problem statement

Reverse-engineering (RE) tools can automatically extract UML class diagrams
from Java source code, but the resulting diagrams are typically too large and
noisy to be immediately useful. This project addresses the following research
questions:

- **RQ1** Can a large language model semantically filter a full UML class diagram,
  extracting a subset of classes relevant to a user query?
- **RQ2** How effective are the proposed methods when applied to industrial
  repositories whose full RE diagram does not fit in the model's context window?

The **target diagram** is defined as the minimal subset of the full RE diagram
that contains all classes needed to answer a user query and excludes
irrelevant ones.

---

## Repository layout

```
llm2uml/
├── README.md                     # this file
├── requirements.txt              # core Python dependencies
├── requirements-embeddings.txt   # optional: local embedding-based retrieval
│
├── configs/
│   ├── config.yaml               # main config (LLM, embeddings, approaches)
│   └── examples/                 # provider-specific config examples
│
├── reverse_engineering/          # Java RE tool: full UML diagram from source code
│   ├── multi_repo_parser.py      # multi-file parser with cross-package type resolution
│   ├── doxygen_extractor.py      # node metadata (methods, fields, descriptions) via Doxygen
│   ├── merge_diagram.py          # merge Doxygen nodes + javalang edges
│   ├── extract_repo.py           # CLI: run full pipeline on a Java repo
│   ├── build_class_code_map.py   # CLI: map FQN -> source code (for RAG context)
│   └── tests/                    # correctness tests with gold edges
│
├── annotation_tool/              # web interface for labelling UML diagrams
│   ├── app.py                    # Flask application
│   ├── converter.py              # graph-to-Mermaid converter
│   ├── json_metrics_enrich.py    # CLI: compute graph metrics for diagram nodes
│   ├── json_filter.py            # CLI: pre-filter nodes by metric threshold
│   ├── json_to_mermaid.py        # CLI: convert diagram JSON to Mermaid classDiagram
│   ├── setup_admin.py            # create the first admin user
│   ├── Dockerfile                # Docker image (Flask only; MongoDB runs externally)
│   ├── config.yml                # MongoDB URI, secret key, host/port
│   ├── data/sample_dataset.json  # example upload format
│   ├── static/                   # CSS and JS (jQuery, MermaidJS integration)
│   ├── templates/                # Jinja2 HTML templates
│   └── tests.py                  # 32 tests (run without MongoDB)
│
├── dataset/
│   ├── annotations.csv           # raw multi-annotator dataset
│   ├── diagrams_raw/             # source UML diagrams (gitignored, not committed)
│   ├── diagrams_normalized/      # normalized diagrams for RAG (gitignored)
│   └── dataset.csv               # consolidated dataset (gitignored, generated)
│
├── scripts/                      # CLI entry points (thin argparse wrappers)
│   ├── build_dataset.py          # annotations.csv -> dataset/dataset.csv
│   ├── normalize_diagrams.py     # diagrams_raw/ -> diagrams_normalized/
│   ├── build_index.py            # build embedding indices (one per diagram)
│   ├── run.py                    # run any approach on the dataset + evaluate
│   ├── eval.py                   # evaluate an existing results directory
│   ├── ablation.py               # side-by-side comparison across approaches
│   ├── run_oracle_baselines.py   # run oracle (ground-truth-aware) baselines
│   ├── run_all_baselines.py      # convenience: run all baselines at once
│   ├── iaa.py                    # inter-annotator agreement on annotations.csv
│   ├── retrieve.py               # debug: run the retriever on a single query
│   ├── eval_retriever.py         # evaluate retriever recall against the dataset
│   ├── check_central_in_anchors.py  # debug: check anchor coverage of central_node
│   ├── anonymize_dataset.py      # strip annotations, keep queries only
│   └── estimate_graph_tokens.py  # estimate token cost of Stage-3 subgraphs
│
├── src/                          # library code (importable)
│   ├── core/                     # shared primitives (io, config, types, tokens, logger)
│   ├── llm/                      # OpenAI-compatible async client, token budget, parser
│   ├── rag/                      # local embedding retrieval (encoder, cache, retriever)
│   ├── eval/                     # metrics, evaluator, IAA, oracle baselines
│   └── approaches/               # pluggable UML-pruning approaches
│       ├── anchor_neighbors/     # RAG anchor + neighbor expansion + LLM prune
│       ├── human_like_agent/     # MCP-based agentic exploration (stub)
│       └── baselines/            # empty / full_diagram / random_subset / top_degree / bm25
│
└── tests/
    ├── unit/                     # unit tests (no LLM, no embedding model)
    ├── integration/              # integration smoke tests (mocked)
    └── fixtures/tiny/            # tiny synthetic dataset for CI
```

---

## Quick start

### 1. Install dependencies

```bash
pip install -r requirements.txt

# Optional: local embedding-based retrieval (requires ~3 GB disk)
pip install -r requirements-embeddings.txt
```

### 2. Configure the LLM

Edit `configs/config.yaml` and set your API key and model:

```yaml
llm:
  base_url: ""                   # empty = OpenAI default; set for OpenRouter, etc.
  api_key: "${OPENAI_API_KEY}"   # reads from environment variable
  model: "gpt-4o-mini"
```

Or export the key as an environment variable:

```bash
export OPENAI_API_KEY="sk-..."
```

### 3. Prepare data

```bash
# Build the consolidated dataset (from raw annotations)
python scripts/build_dataset.py

# Normalize diagrams for retrieval
python scripts/normalize_diagrams.py

# Build embedding indices (required for RAG-based approaches)
python scripts/build_index.py --all
```

### 4. Run an approach

```bash
# List available approaches
python scripts/run.py --list

# Run the anchor-neighbors approach
python scripts/run.py --approach anchor_neighbors

# Run baselines (no LLM needed)
python scripts/run.py --approach empty
python scripts/run.py --approach full_diagram
python scripts/run.py --approach random_subset
python scripts/run.py --approach top_degree
python scripts/run.py --approach bm25

# Restrict to a subset
python scripts/run.py --approach anchor_neighbors --repo apache/hadoop --limit 5
```

### 5. Evaluate results

```bash
python scripts/eval.py \
    --dataset dataset/dataset.csv \
    --results-dir data/results/anchor_neighbors
```

### 6. Side-by-side comparison

```bash
python scripts/ablation.py \
    --approaches empty random_subset top_degree bm25 anchor_neighbors \
    --bootstrap 1000
```

---

## Approaches

Every approach implements the `ApproachRunner` protocol (`src/core/types.py`).

| Name | Status | Description |
|------|--------|-------------|
| `anchor_neighbors` | implemented | RAG retrieval → LLM anchor selection → 1-hop neighbor expansion → LLM prune |
| `human_like_agent` | stub | MCP-based agentic exploration |

---

## Reverse engineering tool

The `reverse_engineering/` module extracts full UML class diagrams from Java
source code using the `javalang` parser. It supports:

- Nested / inner classes with correct FQN construction.
- Cross-package type resolution via import declarations and project namespace.
- All relationship types: Inheritance, Association, Dependency (including
  generics in method parameters, return types, and local variables).

```bash
# Parse a single Java repository
python reverse_engineering/extract_repo.py \
    --input /path/to/my-java-repo \
    --output diagram.json

# Parse multiple repositories
python reverse_engineering/extract_repo.py \
    --input /path/to/repos/ \
    --mode multi \
    --output-dir diagrams/
```

See `reverse_engineering/README.md` for details and test instructions.

---

## Annotation tool

`annotation_tool/` is a web application for human labelling of UML diagrams.
Annotators are shown a diagram and a query, filter the diagram using
betweenness centrality and call-frequency sliders, then label each visible
class as **Required**, **Useful**, or **Irrelevant**.

### Prepare a diagram for upload

```bash
# 1. Compute graph metrics (betweenness, pagerank, etc.)
python annotation_tool/json_metrics_enrich.py \
    --input dataset/diagrams_raw/hadoop.json \
    --output hadoop_enriched.json

# 2. Start the tool (see annotation_tool/README.md for Docker option)
cd annotation_tool && python app.py

# 3. Log in as admin, upload hadoop_enriched.json, assign annotators
```

### Export annotations

After annotation, download `annotations.csv` from the admin panel and place
it at `dataset/annotations.csv`. Then consolidate with majority voting:

```bash
python scripts/build_dataset.py
```

See `annotation_tool/README.md` for the full setup guide.

---

## Dataset

The `dataset/annotations.csv` file contains raw multi-annotator annotations
for the "organic" dataset. Each annotation is a triple:
*(Java repository, natural-language query, target diagram)*.

The consolidated dataset (`dataset/dataset.csv`) is built from these
annotations via majority voting. Source diagrams (`diagrams_raw/`) must be
obtained separately (see `dataset/README.md`).

---

## Tests

```bash
# Unit and integration tests (no LLM or embedding model needed)
pytest tests/

# Reverse-engineering correctness tests
python reverse_engineering/tests/run_tests.py

# Annotation tool tests (no MongoDB needed)
python annotation_tool/tests.py
```
