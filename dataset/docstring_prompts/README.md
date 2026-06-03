# docstring_prompts

LLM prompts used to build the "organic" dataset from Javadoc comments.

Each Javadoc comment goes through the following pipeline steps before becoming
an annotation task in the dataset:

```
Javadoc comment
       │
       ├─── suitability_score.txt   ─── score 4 criteria (0–2 each)
       │         keep if total ≥ threshold
       │
       ├─── taxonomy_classify.txt   ─── classify: SUMMARY / EXPAND /
       │         (optional analysis)     RATIONALE / OTHER
       │
       ├─── quality_score.txt       ─── assign overall quality 0–100
       │         (alternative ranker)
       │
       └─── to_query.txt            ─── rewrite into a UML user query
```

## Files

### `suitability_score.txt`

The primary filter. Asks the model to rate each docstring across four
dimensions, each scored 0–2:

| Criterion | Question |
|-----------|----------|
| `purpose_clarity` | Does the docstring clearly state what the class does? |
| `technical_specificity` | Does it mention concrete technical concepts rather than generic words? |
| `context_grounding` | Does it place the class in a broader subsystem or usage context? |
| `interaction_process_signal` | Does it indicate relationships between entities (inheritance, method calls, etc.)? |

Output: one JSON object per class with all four scores and short
per-criterion explanations.

---

### `quality_score.txt`

An alternative single-score quality ranker (0–100). Used to rank docstrings
by overall documentation quality independent of their suitability as query
sources.

Scoring bands:
- **80–100** — clear purpose, behavior, and context
- **40–79** — partial description, lacks detail
- **0–39** — vague, tautological, or nearly empty

Output: `relevance_score` per class.

---

### `taxonomy_classify.txt`

Classifies each docstring into one of four categories:

| Label | Meaning |
|-------|---------|
| `SUMMARY` | Describes purpose or role ("what it does") |
| `EXPAND` | Describes logic, steps, or workflow ("how it works") |
| `RATIONALE` | Explains a design or implementation choice ("why") |
| `OTHER / INSUFFICIENT` | Too vague, generic, or mixed to classify confidently |

Output: `taxonomy_label` + short `label_explanation` per class.

---

### `to_query.txt`

Rewrites a docstring into a single natural-language UML query. Applied after
filtering — only docstrings that pass the suitability threshold reach this
step.

Rules enforced by the prompt:
- Extract at most 4 core entities (only meaning-critical ones).
- Identify the main process or interaction.
- Use a fixed set of query openings:
  *"Show the main and supporting classes involved in …"*
- The result must be shorter and more abstract than the original docstring.

Output: `core_entities`, `main_process_or_interaction`, `normalized_query`
per class. The `normalized_query` field becomes the user query in the dataset.
