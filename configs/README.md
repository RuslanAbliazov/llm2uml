# configs

YAML configuration files for the llm2uml pipeline.

## `config.yaml`

The main configuration file. All runtime parameters are read from here.
The file supports `${ENV_VAR}` substitution — any value of the form
`"${NAME}"` is replaced with `os.environ["NAME"]` at load time.

### Key sections

#### `llm`

LLM provider settings. The client is OpenAI-API compatible and works with
any provider that exposes an OpenAI-style chat completions endpoint.

```yaml
llm:
  base_url: ""                   # leave empty for OpenAI default; set for OpenRouter, etc.
  api_key: "${OPENAI_API_KEY}"   # reads from environment variable
  model: "gpt-4o-mini"
  temperature: 0.1
  max_tokens: 4096
  timeout: 90
  retry_attempts: 3
  retry_delay: 2
  context_window: 128000         # model context window (tokens)
  output_reserve: 4096           # tokens reserved for the response
  safety_margin: 2000            # extra buffer to absorb estimator error
```

#### `embeddings`

Local embedding model for RAG-based retrieval. Used by approaches `#1`
(opt-in) and `#2` (required).

```yaml
embeddings:
  enabled: false                 # opt-in for approach #1; ignored for approach #2
  model: "BAAI/bge-m3"
  device: "auto"                 # auto | cuda | mps | cpu
  batch_size: 32
  top_k: 300                     # how many top candidates to return
  cache_dir: "data/embeddings"
```

#### `approaches`

Per-approach hyperparameters. Each approach reads its own section;
absent keys fall back to hard-coded defaults inside the runner.

```yaml
approaches:
  random_subset:
    size: 5
    seed: 42

  top_degree:
    size: 5

  bm25:
    size: 5

  anchor_neighbors:
    n_candidates: 10
    n_anchors: 1
    max_subgraph_nodes: 200
    anchor_selector: "llm"       # "llm" or "reranker"

  human_like_agent:
    max_steps: 40
```

#### `paths`

Default filesystem locations. Scripts fall back to these if no CLI override
is given.

```yaml
paths:
  diagrams_raw_dir: "dataset/diagrams_raw"
  diagrams_normalized_dir: "dataset/diagrams_normalized"
  annotations_file: "dataset/annotations.csv"
  dataset_csv: "dataset/dataset.csv"
  results_dir: "data/results"
  logs_dir: "logs"
```

## `examples/`

Provider-specific config snippets showing how to set `base_url` and `api_key`
for various LLM providers (OpenRouter, Together AI, Groq, Ollama, etc.).
