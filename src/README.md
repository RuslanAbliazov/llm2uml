# src

Library code for the llm2uml pipeline. Importable from the repository root.

## Package structure

```
src/
├── core/          # shared primitives
├── llm/           # LLM client and utilities
├── rag/           # local embedding-based retrieval
├── eval/          # evaluation metrics and dataset loader
└── approaches/    # pluggable UML-pruning approaches
```

---

## `core/`

Shared primitives used across the whole project.

| Module | Description |
|--------|-------------|
| `types.py` | `ApproachInputs`, `ApproachResult`, `ApproachRunner` protocol |
| `io.py` | `load_diagram`, `save_diagram`, `load_json`, `save_json` |
| `config.py` | YAML loader with `${ENV_VAR}` substitution |
| `logger.py` | `setup_logger`, `get_logger` |
| `tokens.py` | Token counting (tiktoken) and fast chars/4 estimator |

**Key invariant** (`types.py`): `ApproachInputs` deliberately omits
`central_node` and the per-sample annotations to prevent ground-truth leakage
into any approach.

---

## `llm/`

OpenAI-compatible async LLM client and supporting utilities.

| Module | Description |
|--------|-------------|
| `client.py` | `LLMClient`: async client with retries, `ContextOverflowError` detection |
| `budget.py` | `TokenBudget`: context window management, `fits()` check |
| `parser.py` | Tolerant JSON parser for LLM responses (handles fences, extraction) |
| `prompt_loader.py` | `load_prompt`, `render_prompt` — load `.txt` templates with `{var}` substitution |

All LLM calls are async. Parallelism is controlled by `max_parallel_requests`
in `configs/config.yaml`.

---

## `rag/`

Local embedding-based retrieval for the anchor-selection stage.

| Module | Description |
|--------|-------------|
| `encoder.py` | `LocalEncoder`: sentence-transformers wrapper with device auto-detection |
| `node_to_text.py` | Graph-aware text serialization of a UML node for embedding |
| `cache.py` | On-disk embedding cache with hash-based freshness checks |
| `retriever.py` | `retrieve_top_k`: cosine-similarity top-K search |
| `reranker.py` | `LocalReranker`: cross-encoder re-ranking for anchor selection |

Requires `pip install -r requirements-embeddings.txt`.

---

## `eval/`

Evaluation infrastructure.

| Module | Description |
|--------|-------------|
| `annotations.py` | Load the consolidated `dataset.csv` |
| `metrics.py` | Per-sample precision, recall (required/useful/overall), F1 |
| `evaluator.py` | Evaluate a results directory against the dataset |
| `iaa.py` | Cohen's κ / Fleiss' κ / percent agreement on `annotations.csv` |
| `oracle_baselines.py` | Ground-truth-aware baselines: `central_plus_neighbors`, `gold_only` |

**Metrics:**
- `recall_required`: fraction of gold `required` classes that were predicted.
- `recall_useful`: fraction of gold `useful` classes that were predicted.
- `recall_overall`: fraction of all gold (required ∪ useful) classes predicted.
- `precision_known`: 1 − (known-irrelevant predictions / all predictions).
- `precision_strict`: (relevant predictions) / (all predictions).
- `f1_score`: harmonic mean of `precision_known` and `recall_overall`.

---

## `approaches/`

Pluggable UML-pruning approaches.

Every approach implements `ApproachRunner` (see `core/types.py`):

```python
class ApproachRunner(Protocol):
    name: str
    async def run(self, inputs: ApproachInputs) -> ApproachResult: ...
    async def aclose(self) -> None: ...
```

To add a new approach:
1. Create `src/approaches/<name>/runner.py` with `build_runner(cfg)`.
2. Register it in `src/approaches/__init__.py::REGISTRY`.
3. Add prompts to `src/approaches/<name>/prompts/`.

### Registered approaches

| Name | Description |
|------|-------------|
| `anchor_neighbors` | RAG retrieval → LLM anchor selection → 1-hop expansion → LLM prune |
| `human_like_agent` | (stub) MCP-based agentic exploration |
| `empty` | Predicts empty subgraph (floor baseline) |
| `full_diagram` | Predicts the entire diagram (ceiling baseline for recall) |
| `random_subset` | Predicts `size` random nodes (seeded per sample for reproducibility) |
| `top_degree` | Predicts `size` highest-degree nodes (query-agnostic) |
| `bm25` | Predicts `size` nodes by BM25 score against the query |

See individual approach READMEs under `src/approaches/<name>/README.md`.
