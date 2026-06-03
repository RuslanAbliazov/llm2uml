# scripts

CLI entry points for the llm2uml pipeline. All scripts are thin `argparse`
wrappers around library code in `src/`. Run from the repository root.

## Data preparation

### `build_dataset.py`

Build the consolidated annotation dataset from raw `annotations.csv`.

Applies majority voting across annotators, resolves each `central_node`
to its repository, and writes a clean CSV.

```bash
python scripts/build_dataset.py \
    --annotations dataset/annotations.csv \
    --diagrams-dir dataset/diagrams_raw \
    --output dataset/dataset.csv

# Keep samples with only a single annotator
python scripts/build_dataset.py --keep-single

# Exclude a specific annotator
python scripts/build_dataset.py --exclude-annotator USERNAME
```

### `normalize_diagrams.py`

Normalize source UML diagrams for the RAG pipeline. Strips noisy edge
fields, deduplicates edges, and writes the result to `diagrams_normalized/`.

```bash
python scripts/normalize_diagrams.py \
    --input-dir dataset/diagrams_raw \
    --output-dir dataset/diagrams_normalized
```

### `build_index.py`

Build embedding indices for normalized diagrams. Required for any
approach that uses the RAG retriever.

```bash
# Build for all diagrams
python scripts/build_index.py --all

# Build for a single diagram
python scripts/build_index.py --diagram dataset/diagrams_normalized/hadoop.json

# Force rebuild even if a valid cache exists
python scripts/build_index.py --all --force
```

---

## Running approaches

### `run.py`

Run any registered approach over the dataset and evaluate the results.

```bash
# List all registered approaches
python scripts/run.py --list

# Run an approach on the whole dataset
python scripts/run.py --approach anchor_neighbors

# Run baselines (no LLM calls needed)
python scripts/run.py --approach empty
python scripts/run.py --approach full_diagram
python scripts/run.py --approach random_subset
python scripts/run.py --approach top_degree
python scripts/run.py --approach bm25

# Restrict to a subset
python scripts/run.py --approach anchor_neighbors --repo apache/hadoop
python scripts/run.py --approach anchor_neighbors --limit 5
python scripts/run.py --approach anchor_neighbors --sample-id <id>

# Skip the automatic evaluation step
python scripts/run.py --approach anchor_neighbors --no-eval
```

Results are written to `data/results/<approach>/`.

### `run_all_baselines.py`

Convenience script that runs all baselines (query-agnostic, lexical, and
oracle) in one command.

```bash
python scripts/run_all_baselines.py

# Skip BM25 (if rank_bm25 is not installed)
python scripts/run_all_baselines.py --skip-bm25

# Skip oracle baselines
python scripts/run_all_baselines.py --skip-oracle
```

### `run_oracle_baselines.py`

Run oracle baselines that intentionally look at ground truth to provide
upper bounds for evaluation.

```bash
# Run all oracles
python scripts/run_oracle_baselines.py

# Run a specific oracle
python scripts/run_oracle_baselines.py --baselines central_plus_neighbors
```

---

## Evaluation

### `eval.py`

Evaluate an existing results directory against the consolidated dataset.

```bash
python scripts/eval.py \
    --dataset dataset/dataset.csv \
    --results-dir data/results/anchor_neighbors \
    --output data/results/anchor_neighbors/evaluation_report.json
```

### `ablation.py`

Side-by-side comparison of multiple approaches with optional bootstrap
confidence intervals.

```bash
# Compare baselines and the real approach
python scripts/ablation.py \
    --approaches empty random_subset bm25 anchor_neighbors \
    --bootstrap 1000

# Include pre-generated oracle results
python scripts/ablation.py \
    --approaches empty bm25 anchor_neighbors \
    --include-existing-dir oracle_gold_only=data/results/oracle_gold_only \
    --skip-generation
```

### `iaa.py`

Compute inter-annotator agreement on the raw `annotations.csv`.

```bash
python scripts/iaa.py --annotations dataset/annotations.csv

# Save full report as JSON
python scripts/iaa.py --output reports/iaa.json

# Exclude an annotator
python scripts/iaa.py --exclude-annotator USERNAME
```

---

## Debugging / diagnostics

### `retrieve.py`

Run the embedding retriever on a single query (no LLM calls).

```bash
python scripts/retrieve.py \
    --diagram dataset/diagrams_normalized/ghidra.json \
    --query "Show classes responsible for defining external locations" \
    --output data/results/ghidra_retrieved.json \
    --top-k 50
```

### `eval_retriever.py`

Evaluate retriever recall against the full dataset.

```bash
# Sweep top-K values
python scripts/eval_retriever.py --top-k 100 300 500

# Show missed classes
python scripts/eval_retriever.py --repo NationalSecurityAgency/ghidra --show-misses
```

### `check_central_in_anchors.py`

Check whether the `central_node` of each sample was recovered by the anchor
selection stage.

```bash
python scripts/check_central_in_anchors.py
python scripts/check_central_in_anchors.py --repo apache/hadoop --show-misses-only
```

### `estimate_graph_tokens.py`

Estimate the token cost of Stage-3 subgraph files.

```bash
python scripts/estimate_graph_tokens.py --directory data/stage3_graphs
```

### `anonymize_dataset.py`

Strip annotation labels from the dataset, keeping only queries (for sharing).

```bash
python scripts/anonymize_dataset.py \
    --input dataset/dataset.csv \
    --output dataset/dataset_queries.csv
```
