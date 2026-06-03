# annotation_tool

Web-based annotation interface for labelling UML class diagrams.

Annotators are shown a diagram and a natural-language query, then label each
class as **Required**, **Useful**, or **Irrelevant** with respect to that
query. The tool supports multi-annotator workflows: every annotator works on
their own copy of each sample, and all annotations are exported together to
`dataset/annotations.csv` for majority-vote consolidation
(`scripts/build_dataset.py`).

Based on [arboreal](https://github.com/i-need-a-pencil/arboreal).

---

## Stack

- **Backend:** Flask, Flask-PyMongo
- **Frontend:** HTML, CSS, jQuery, MermaidJS
- **Database:** MongoDB (local, self-hosted, or free Atlas tier)

---

## Annotation workflow

### Phase 1 — Diagram filtering

Two sliders let the annotator reduce the diagram to a manageable size before
labelling:

- **Betweenness Centrality ≥** — keeps structurally important nodes (graph
  hubs).
- **Min. Entity Calls ≥** — keeps frequently referenced classes.

Entities below the thresholds are removed from the Mermaid rendering; the
layout reflows automatically. When satisfied, the annotator clicks
**"Go to Entity-Level Edit →"**.

### Phase 2 — Entity labelling

Sliders lock. Clicking a node in the diagram opens a label panel:

- **Required** — essential for answering the query.
- **Useful** — provides helpful context, not strictly essential.
- **Irrelevant** — does not belong in the target diagram.

The annotator can return to Phase 1 to readjust thresholds, save progress at
any point, or finalize the annotation.

---

## Preparing data

Before uploading to the tool, diagram JSONs must be enriched with per-node
graph metrics (betweenness centrality, PageRank, etc.) that drive the Phase 1
sliders.

### Step 1 — Compute graph metrics

```bash
python annotation_tool/json_metrics_enrich.py \
    --input dataset/diagrams_raw/hadoop.json \
    --output hadoop_enriched.json
```

This adds a `"metrics"` field to every node with `in_degree`, `out_degree`,
`pagerank`, and `betweenness`.

**Requires:** `pip install networkx`

### Step 2 — (Optional) Pre-filter by threshold

```bash
python annotation_tool/json_filter.py hadoop_enriched.json \
    --betweenness 0.001 \
    --output hadoop_filtered.json
```

Drops nodes below the given metric thresholds before upload, and removes
dangling edges automatically.

### Step 3 — (Optional) Preview as Mermaid

```bash
python annotation_tool/json_to_mermaid.py \
    --input hadoop_enriched.json \
    --filter Inheritance \
    --output hadoop.mmd
```

Converts the diagram to Mermaid `classDiagram` syntax for a quick visual
check. Accepts `--filter Inheritance | Association | Dependency`.

### Step 4 — Upload to the tool

The upload endpoint accepts a JSON array. Each item must follow the schema
described in the [Data format](#data-format) section below.

---

## Running the tool

### Option A — Local (without Docker)

```bash
cd annotation_tool

# 1. Install dependencies
pip install -r requirements.txt

# 2. Start MongoDB (if not already running)
mongod --dbpath /path/to/dbdir &

# 3. (Optional) Adjust config.yml if using a non-default MongoDB URI
#    or set the MONGO_URI environment variable

# 4. Create the first admin user
python setup_admin.py

# 5. Start the server (http://localhost:5000)
python app.py
```

### Option B — Docker

The Docker image contains only the Flask application (~130 MB). MongoDB runs
externally — on the host machine, a remote server, or
[Atlas free tier](https://www.mongodb.com/atlas).

```bash
# Build
docker build -t annotation-tool annotation_tool/

# Run with a local MongoDB on the host
docker run -d \
    --network host \
    -e MONGO_URI="mongodb://localhost:27017/arboreal_zoomer" \
    --name annotation-tool \
    annotation-tool

# Run with MongoDB Atlas
docker run -d \
    -p 5000:5000 \
    -e MONGO_URI="mongodb+srv://user:pass@cluster.mongodb.net/arboreal_zoomer" \
    -e SECRET_KEY="your-random-secret" \
    --name annotation-tool \
    annotation-tool

# Create the admin user inside the container
docker exec -it annotation-tool python setup_admin.py
```

> On Linux add `--add-host=host.docker.internal:host-gateway` if using
> `host.docker.internal` to reach the host.

### Configuration

`config.yml` (read at startup; environment variables take precedence):

```yaml
mongodb:
  uri: "mongodb://localhost:27017/arboreal_zoomer"

app:
  secret_key: "change-this-to-a-random-string"   # change before deployment
  host: "0.0.0.0"
  port: 5000
```

| Environment variable | Overrides | Example |
|---|---|---|
| `MONGO_URI` | `mongodb.uri` | `mongodb+srv://user:pass@host/db` |
| `SECRET_KEY` | `app.secret_key` | any random string |

---

## Tests

The test suite mocks the database layer and runs without a live MongoDB.

```bash
python annotation_tool/tests.py

# or with pytest
python -m pytest annotation_tool/tests.py -v
```

32 tests covering: converter logic, all 21 routes, annotation page rendering,
interaction logging, admin pages, static assets (JS syntax, CSS, templates).

---

## Admin features

| URL | Description |
|-----|-------------|
| `/admin` | Dashboard: task list, upload new dataset |
| `/admin/upload` | Upload a JSON dataset file, assign a task name |
| `/admin/view_annotations` | Browse all annotations across all annotators |
| `/admin/view_interactions` | Browse raw interaction event logs |
| `/admin/trajectory` | Visualize slider-adjustment trajectories per annotator |
| `/admin/export_annotations` | Download `annotations.csv` (the raw annotation file) |
| `/admin/export_interactions` | Download `interaction_logs.json` |
| `/admin/manage_users` | Create / delete annotator and admin accounts |

### Exporting annotations

Go to **Admin Dashboard → Export Annotations** or visit
`/admin/export_annotations` directly. The downloaded `annotations.csv` is the
raw multi-annotator file that feeds `scripts/build_dataset.py`.

---

## Interaction logging

Every annotator action is silently timestamped and sent to the server in
batches (not visible to annotators). Logged events include:

| Event | Captured data |
|-------|---------------|
| `session_start` / `session_end` | Entity count, viewport, restored state, total duration |
| `slider_move` | Both BC and calls thresholds, visible entity count |
| `phase_enter_entity_edit` | Thresholds at transition, entity counts, time in slider phase |
| `phase_back_to_sliders` | Annotation snapshot, time in labelling phase |
| `entity_select` / `entity_annotate` / `entity_clear` | Entity ID, label, dwell time |
| `save` / `finalize` | Full state snapshot |
| `visibility_change` | Tab hidden/visible |
| `diagram_scroll` / `viewport_resize` | Position / dimensions |

Logs are accessible to admins at `/admin/view_interactions` and exportable
as JSON from `/admin/export_interactions`.

---

## Data format

Upload datasets as a JSON array (or a single object for one sample). Each
item must have:

```json
{
    "central_node": "com.example.PersonService",
    "query": "Show the main classes involved in person management.",
    "nodes": [
        {
            "type": "class",
            "name": "PersonService",
            "node_id": "com.example.PersonService",
            "methods": ["public findById(long id)", "public save(Person p)"],
            "description": "Service layer for person management.",
            "metrics": {
                "betweenness": 0.42,
                "calls_in_code": 15,
                "pagerank": 0.031,
                "in_degree": 3,
                "out_degree": 7
            }
        }
    ],
    "edges": [
        {
            "node_id_from": "com.example.PersonService",
            "node_id_to": "com.example.entities.Person",
            "description": "Dependency",
            "subdescription": "RETURN_TYPE",
            "label": "function findById"
        }
    ]
}
```

`central_node` is the focus class of the annotation task — it is highlighted
in the diagram. The `metrics` field is required for the Phase 1 sliders. Use
`json_metrics_enrich.py` to compute metrics from a raw diagram JSON.

See `data/sample_dataset.json` for a complete example.

---

## Utility scripts

| Script | Purpose |
|--------|---------|
| `json_metrics_enrich.py` | Compute NetworkX graph metrics and attach to each node |
| `json_filter.py` | Pre-filter diagram nodes by metric thresholds |
| `json_to_mermaid.py` | Convert diagram JSON to Mermaid `classDiagram` for preview |

All scripts use `argparse` and accept `--help`.

---

## Security note

This tool was not audited for security vulnerabilities. Use it only in a
trusted internal network environment.
