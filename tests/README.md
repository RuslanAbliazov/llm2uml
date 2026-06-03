# tests

Unit and integration tests for the llm2uml pipeline.

All tests run without an LLM API key or embedding model, making them suitable
for CI environments.

## Running

```bash
# Run all tests from the repository root
pytest tests/

# Run unit tests only
pytest tests/unit/

# Run integration tests only
pytest tests/integration/

# Run with verbose output
pytest tests/ -v
```

## Structure

### `unit/`

Tests for individual modules in isolation.

| File | What is tested |
|------|---------------|
| `test_metrics.py` | Precision, recall, F1 calculations |
| `test_baselines.py` | All query-agnostic and BM25 baselines |
| `test_budget.py` | `TokenBudget` fits / remaining calculations |
| `test_compressor.py` | `filter_subgraph`, `build_class_representation` |
| `test_autosplit.py` | Autosplit driver recursion and merge logic |
| `test_iaa.py` | Cohen's κ / Fleiss' κ / percent agreement |
| `test_oracle_baselines.py` | `predict_central_plus_neighbors`, `predict_gold_only` |

### `integration/`

Higher-level smoke tests.

| File | What is tested |
|------|---------------|
| `test_baselines_smoke.py` | Run all baselines on the tiny fixture dataset |
| `test_pipeline_mock.py` | Mocked pipeline run (requires `pytest-asyncio`) |

### `fixtures/tiny/`

Synthetic micro-dataset used by integration tests:
- `annotations_raw.csv` — raw annotations.
- `dataset.csv` — pre-built consolidated dataset.
- `diagrams_normalized/` — small synthetic diagram JSONs.
