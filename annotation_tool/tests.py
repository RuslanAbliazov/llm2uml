"""
tests.py — Arboreal Zoomer test suite

Runs without MongoDB by mocking the database layer.
Usage: python tests.py   or   python -m pytest tests.py -v
"""

import json
import os
import re
import sys
import unittest

from bson import ObjectId

from app import app
from app import mongo

# ── Mock modules ──────────────────────────────────────────────────────────

_NEED_MOCKS = False

for mod in ("pymongo", "flask_pymongo", "bson", "pydantic"):
    try:
        __import__(mod)
    except ImportError:
        _NEED_MOCKS = True
        break

if _NEED_MOCKS:
    import types
    import hashlib
    import time
    import struct
    import random as _rng

    if "bson" not in sys.modules:
        bson = types.ModuleType("bson")


        class ObjectId:
            def __init__(self, oid=None):
                self._id = str(oid) if oid else hashlib.md5(
                    struct.pack("df", time.time(), _rng.random())).hexdigest()[:24]

            def __str__(self): return self._id

            def __repr__(self): return f"ObjectId('{self._id}')"

            def __eq__(self, o): return str(self) == str(o)

            def __hash__(self): return hash(self._id)


        bson.ObjectId = ObjectId
        sys.modules["bson"] = bson

    if "pydantic" not in sys.modules:
        pydantic = types.ModuleType("pydantic")


        class ConfigDict(dict):
            pass


        class BaseModel:
            model_config = {}

            def __init__(self, **kw):
                for k in getattr(self.__class__, "__annotations__", {}):
                    setattr(self, k, kw.get(k))
                for k, v in kw.items():
                    if not hasattr(self, k): setattr(self, k, v)

            def __getitem__(self, k):
                return getattr(self, k)

            def __setitem__(self, k, v):
                setattr(self, k, v)

            def get(self, k, d=None):
                return getattr(self, k, d)

            def model_dump(self, mode=None):
                r = {}
                for k in getattr(self.__class__, "__annotations__", {}):
                    v = getattr(self, k, None)
                    if isinstance(v, list):
                        v = [x.model_dump(mode=mode) if isinstance(x, BaseModel) else x for x in v]
                    elif isinstance(v, BaseModel):
                        v = v.model_dump(mode=mode)
                    r[k] = v
                return r


        pydantic.BaseModel = BaseModel
        pydantic.ConfigDict = ConfigDict
        sys.modules["pydantic"] = pydantic

    if "pymongo" not in sys.modules:
        sys.modules["pymongo"] = types.ModuleType("pymongo")

    if "flask_pymongo" not in sys.modules:
        fm = types.ModuleType("flask_pymongo")


        class _Cur(list):
            def sort(self, *a, **kw): return self

            def limit(self, *a, **kw): return self


        class _Col:
            def find_one(self, *a, **kw): return None

            def find(self, *a, **kw): return _Cur()

            def insert_one(self, d, *a, **kw):
                from bson import ObjectId as OID
                d.setdefault("_id", OID())
                return type("R", (), {"inserted_id": d["_id"]})()

            def insert_many(self, *a, **kw): pass

            def update_one(self, *a, **kw): pass

            def delete_one(self, *a, **kw): pass

            def delete_many(self, *a, **kw): pass

            def count_documents(self, *a, **kw): return 0

            def aggregate(self, *a, **kw): return []


        class PyMongo:
            def __init__(self, app=None):
                self.db = type("DB", (), {"__getattr__": lambda s, n: _Col()})()


        fm.PyMongo = PyMongo
        sys.modules["flask_pymongo"] = fm

SAMPLE_PATH = os.path.join(os.path.dirname(__file__), "data", "sample_dataset.json")


def load_sample():
    with open(SAMPLE_PATH) as f:
        return json.load(f)


def make_template_doc(sample, sample_id="test_001"):
    return {
        "_id": ObjectId(),
        "task_id": ObjectId(),
        "sample_id": sample_id,
        "central_node": sample.get("central_node", ""),
        "query": sample.get("query", ""),
        "nodes": sample.get("nodes", []),
        "edges": sample.get("edges", []),
        "entity_annotations": {},
        "slider_state": {"bc_threshold": 0, "calls_threshold": 0},
        "notes": "",
        "status": "Not Annotated",
        "annotator": "",
        "template": True,
    }


def patch_db(doc, sample_id):
    class _Cur(list):
        def sort(self, *a, **kw): return self

        def limit(self, *a, **kw): return self

    class Col:
        def find_one(self, q=None, *a, **kw):
            if q and q.get("sample_id") == sample_id:
                return doc.copy()
            return None

        def find(self, *a, **kw): return _Cur()

        def insert_one(self, d, *a, **kw):
            d["_id"] = ObjectId()
            doc.update(d)
            return type("R", (), {"inserted_id": d["_id"]})()

        def insert_many(self, *a, **kw): pass

        def update_one(self, *a, **kw): pass

        def count_documents(self, *a, **kw): return 0

        def aggregate(self, *a, **kw): return []

        def delete_one(self, *a, **kw): pass

        def delete_many(self, *a, **kw): pass

    col = Col()
    mongo.db = type("DB", (), {"__getattr__": lambda s, n: col})()


# ══════════════════════════════════════════════════════════════════════════

class TestDataFormat(unittest.TestCase):
    """Verify the sample data matches expected format."""

    def setUp(self):
        self.data = load_sample()

    def test_has_required_keys(self):
        for k in ("central_node", "nodes", "edges", "query"):
            self.assertIn(k, self.data)

    def test_node_count(self):
        self.assertEqual(len(self.data["nodes"]), 111)

    def test_edge_count(self):
        self.assertEqual(len(self.data["edges"]), 127)

    def test_node_has_metrics(self):
        for n in self.data["nodes"]:
            self.assertIn("metrics", n)
            self.assertIn("betweenness", n["metrics"])
            self.assertIn("calls_in_code", n["metrics"])

    def test_node_fields(self):
        for n in self.data["nodes"]:
            self.assertIn("node_id", n)
            self.assertIn("name", n)
            self.assertIn("type", n)

    def test_edge_fields(self):
        for e in self.data["edges"]:
            self.assertIn("node_id_from", e)
            self.assertIn("node_id_to", e)
            self.assertIn("description", e)

    def test_central_node_in_nodes(self):
        ids = {n["node_id"] for n in self.data["nodes"]}
        self.assertIn(self.data["central_node"], ids)


class TestRoutes(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True

    def test_index(self):
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_login_page(self):
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Sign In", resp.data)

    def test_protected_redirect(self):
        for p in ["/help", "/dashboard", "/admin", "/logout"]:
            self.assertEqual(self.client.get(p).status_code, 302)

    def test_api_requires_auth(self):
        resp = self.client.post("/api/log_interactions",
                                data=json.dumps({"events": []}), content_type="application/json")
        self.assertEqual(resp.status_code, 302)

    def test_route_count(self):
        rules = [r.rule for r in app.url_map.iter_rules()
                 if r.rule != "/static/<path:filename>"]
        self.assertEqual(len(rules), 21)


class TestAnnotatePage(unittest.TestCase):
    SID = "test_001"

    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        self.sample = load_sample()
        self.doc = make_template_doc(self.sample, self.SID)
        patch_db(self.doc, self.SID)

    def _login(self, role="annotator"):
        with self.client.session_transaction() as s:
            s["username"] = "u"
            s["role"] = role
            s["mode"] = "light"

    def test_renders(self):
        self._login()
        self.assertEqual(self.client.get(f"/annotate/{self.SID}").status_code, 200)

    def test_has_graph_data(self):
        self._login()
        html = self.client.get(f"/annotate/{self.SID}").data.decode()
        m = re.search(r'id="graph-data-json"[^>]*>(.*?)</script>', html, re.DOTALL)
        self.assertIsNotNone(m)
        g = json.loads(m.group(1))
        self.assertEqual(len(g["nodes"]), 111)
        self.assertEqual(len(g["edges"]), 127)

    def test_has_entity_metrics(self):
        self._login()
        html = self.client.get(f"/annotate/{self.SID}").data.decode()
        m = re.search(r'id="entity-metrics-json"[^>]*>(.*?)</script>', html, re.DOTALL)
        self.assertIsNotNone(m)
        metrics = json.loads(m.group(1))
        self.assertEqual(len(metrics), 111)
        for v in metrics.values():
            self.assertIn("bc", v)
            self.assertIn("calls", v)

    def test_has_central_node(self):
        self._login()
        html = self.client.get(f"/annotate/{self.SID}").data.decode()
        self.assertIn('data-central-node="', html)

    def test_has_ui_elements(self):
        self._login()
        html = self.client.get(f"/annotate/{self.SID}").data.decode()
        for needle in ["slider-bc", "slider-calls", "btn-go-entity-edit",
                       "annotation-toolbar", "diagram-render", "annotate.js",
                       "mermaid", "node-context-menu", "project-tree",
                       "code-popup", "highlight.js"]:
            self.assertIn(needle, html, f"Missing: {needle}")

    def test_has_query_in_navbar(self):
        self._login()
        html = self.client.get(f"/annotate/{self.SID}").data.decode()
        self.assertIn("nav-query", html)
        self.assertIn("deduplicate", html)

    def test_post_save(self):
        self._login()
        annotation_object = {"action": "save",
                             "entity_annotations": {},
                             "slider_state": {"bc_threshold": 0,
                                              "calls_threshold": 0},
                             "notes": ""
                             }
        resp = self.client.post(f"/annotate/{self.SID}",
                                data=json.dumps(annotation_object),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("redirect", resp.get_json())

    def test_post_finalize(self):
        self._login()
        annotation_object = {"action": "finalize",
                             "entity_annotations": {},
                             "slider_state": {"bc_threshold": 0,
                                              "calls_threshold": 0},
                             "notes": ""
                             }
        resp = self.client.post(f"/annotate/{self.SID}",
                                data=json.dumps(annotation_object),
                                content_type="application/json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("redirect", resp.get_json())


class TestInteractionLogging(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        patch_db(make_template_doc(load_sample()), "x")

    def _login(self):
        with self.client.session_transaction() as s:
            s["username"] = "u"
            s["role"] = "annotator"

    def test_log_batch(self):
        self._login()
        resp = self.client.post("/api/log_interactions",
                                data=json.dumps(
                                    {"events": [
                                        {"sample_id": "s",
                                         "timestamp": "t",
                                         "event_type": "slider_move",
                                         "event_data": {"bc": 0.001, "calls": 0.1}},
                                    ]}),
                                content_type="application/json")
        self.assertEqual(resp.get_json()["logged"], 1)

    def test_log_empty(self):
        self._login()
        resp = self.client.post("/api/log_interactions",
                                data=json.dumps({"events": []}), content_type="application/json")
        self.assertEqual(resp.get_json()["logged"], 0)


class TestAdminPages(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        app.config["TESTING"] = True
        patch_db(make_template_doc(load_sample()), "x")

    def _admin(self):
        with self.client.session_transaction() as s:
            s["username"] = "a"
            s["role"] = "admin"
            s["mode"] = "dark"

    def _annotator(self):
        with self.client.session_transaction() as s:
            s["username"] = "u"
            s["role"] = "annotator"

    def test_admin_pages_render(self):
        self._admin()
        for p in ["/admin", "/admin/trajectory", "/admin/view_interactions",
                  "/admin/view_annotations", "/admin/manage_users", "/admin/upload"]:
            self.assertEqual(self.client.get(p).status_code, 200, f"{p} failed")

    def test_deny_annotator(self):
        self._annotator()
        for p in ["/admin", "/admin/trajectory", "/admin/view_interactions"]:
            self.assertEqual(self.client.get(p).status_code, 302)


class TestStaticAssets(unittest.TestCase):
    def test_js_syntax(self):
        js = os.path.join(os.path.dirname(__file__), "static", "js", "annotate.js")
        if os.system(f"node --check {js} 2>/dev/null") != 0:
            self.skipTest("Node.js not available")

    def test_css_balanced(self):
        with open(os.path.join(os.path.dirname(__file__), "static", "css", "style.css")) as f:
            css = f.read()
        self.assertEqual(css.count("{"), css.count("}"))

    def test_templates_parse(self):
        from jinja2 import Environment, FileSystemLoader
        env = Environment(loader=FileSystemLoader(
            os.path.join(os.path.dirname(__file__), "templates")))
        for fn in os.listdir(os.path.join(os.path.dirname(__file__), "templates")):
            if fn.endswith(".html"):
                try:
                    env.get_template(fn)
                except Exception as e:
                    self.fail(f"{fn}: {e}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
