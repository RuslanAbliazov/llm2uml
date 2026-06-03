import csv
import io
import json
import logging
import os
from datetime import datetime, timezone
from functools import wraps

import yaml
from bson import ObjectId
from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_pymongo import PyMongo
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)

with open("config.yml", "r") as ymlfile:
    cfg = yaml.safe_load(ymlfile)

app.config["MONGO_URI"] = os.environ.get("MONGO_URI", cfg["mongodb"]["uri"])
app.secret_key = os.environ.get("SECRET_KEY", cfg["app"]["secret_key"])

mongo = PyMongo(app)


# ---------- Helpers ----------


class MongoJSONEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, ObjectId):
            return str(o)
        if isinstance(o, datetime):
            return o.isoformat()
        return super().default(o)


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "username" not in session:
            flash("Please login first", "warning")
            return redirect(url_for("login"))
        return f(*args, **kwargs)

    return decorated_function


def admin_required(f):
    @wraps(f)
    @login_required
    def decorated_function(*args, **kwargs):
        if session.get("role") != "admin":
            flash("Unauthorized", "danger")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)

    return decorated_function


# ---------- Home / Index ----------


@app.route("/")
def index():
    if "username" in session:
        return redirect(url_for("dashboard"))
    return render_template("index.html", mode=session.get("mode", "light"))


@app.route("/help")
@login_required
def help_page():
    return render_template("help.html", mode=session.get("mode", "light"))


# ---------- Login / Logout ----------


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        user = mongo.db.users.find_one({"username": username})
        if user and check_password_hash(user["password"], password):
            session["username"] = username
            session["role"] = user.get("role", "annotator")
            flash("Logged in successfully", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid credentials", "danger")
    return render_template("login.html", mode=session.get("mode", "light"))


@app.route("/logout")
@login_required
def logout():
    session.clear()
    flash("Logged out", "info")
    return redirect(url_for("login"))


# ---------- Dashboard ----------


@app.route("/dashboard")
@login_required
def dashboard():
    if session["role"] == "admin":
        return redirect(url_for("admin_dashboard"))

    tasks = list(mongo.db.tasks.find())
    for task in tasks:
        template_count = mongo.db.annotations.count_documents(
            {"task_id": task["_id"], "template": True}
        )
        annotations = list(
            mongo.db.annotations.find(
                {"task_id": task["_id"], "annotator": session["username"]}
            )
        )
        counts = {"Not Annotated": 0, "In Progress": 0, "Finalized": 0}
        for ann in annotations:
            counts[ann["status"]] = counts.get(ann["status"], 0) + 1
        task["annotation_counts"] = counts
        task["total"] = template_count

    return render_template(
        "dashboard.html", tasks=tasks, mode=session.get("mode", "light")
    )


# ---------- Dataset ----------


@app.route("/dataset")
def dataset():
    selected_task_id = request.args.get("task_id")
    tasks = list(mongo.db.tasks.find())
    query = {}

    if selected_task_id:
        try:
            query["task_id"] = ObjectId(selected_task_id)
        except Exception:
            flash("Invalid dataset selected", "danger")
            return redirect(url_for("dataset"))

    if "username" in session:
        if session["role"] != "admin":
            template_annotations = list(
                mongo.db.annotations.find({**query, "template": True})
            )
            user_annotations = list(
                mongo.db.annotations.find(
                    {**query, "annotator": session["username"], "template": False}
                )
            )
            samples = {}
            for t in template_annotations:
                samples[t["sample_id"]] = t
            for ua in user_annotations:
                samples[ua["sample_id"]] = ua
            annotations = list(samples.values())
        else:
            annotations = list(mongo.db.annotations.find({**query, "template": True}))
    else:
        annotations = list(
            mongo.db.annotations.find(
                {**query, "template": True, "status": {"$ne": "Not Annotated"}}
            )
        )

    return render_template(
        "dataset.html",
        tasks=tasks,
        selected_task_id=selected_task_id,
        annotations=annotations,
        mode=session.get("mode", "light"),
    )


# ---------- Annotate ----------


@app.route("/annotate/<sample_id>", methods=["GET", "POST"])
@login_required
def annotate(sample_id):
    annotation = mongo.db.annotations.find_one(
        {"sample_id": sample_id, "annotator": session["username"]}
    )

    if not annotation:
        template = mongo.db.annotations.find_one(
            {"sample_id": sample_id, "template": True}
        )
        if not template:
            flash("Sample not found", "danger")
            return redirect(url_for("dashboard"))
        template.pop("_id")
        template.update(
            {
                "annotator": session["username"],
                "template": False,
                "entity_annotations": {},
                "slider_state": {"bc_threshold": 0, "calls_threshold": 0},
                "notes": "",
            }
        )
        oid = mongo.db.annotations.insert_one(template).inserted_id
        annotation = mongo.db.annotations.find_one({"_id": oid})

    # Build graph_data and entity_metrics from stored nodes/edges
    nodes = annotation.get("nodes", [])
    edges = annotation.get("edges", [])
    graph_data = {"nodes": nodes, "edges": edges}

    entity_metrics = {}
    for n in nodes:
        m = n.get("metrics", {})
        entity_metrics[n["node_id"]] = {
            "bc": m.get("betweenness", 0),
            "calls": m.get("calls_in_code", 0),
            "pagerank": m.get("pagerank", 0),
            "in_degree": m.get("in_degree", 0),
            "out_degree": m.get("out_degree", 0),
        }

    if request.method == "POST":
        data = request.get_json()
        action = data.get("action")
        entity_annotations = data.get("entity_annotations", {})
        slider_state = data.get("slider_state", {})
        notes = data.get("notes", "")
        status = "Finalized" if action == "finalize" else "In Progress"

        logging.info(
            f'Saving {annotation["_id"]}, entities={entity_annotations}, status={status}'
        )

        mongo.db.annotations.update_one(
            {"_id": annotation["_id"]},
            {
                "$set": {
                    "entity_annotations": entity_annotations,
                    "slider_state": slider_state,
                    "notes": notes,
                    "status": status,
                }
            },
        )

        message = "Annotation {}.".format(
            "finalized" if action == "finalize" else "saved"
        )
        logging.info(message)
        flash(message, "success")

        if action == "finalize":
            task_id = str(annotation["task_id"])
            return jsonify(
                {"redirect": url_for("dataset", task_id=task_id), "message": message}
            )
        return jsonify({"message": message})

    annotation["_id"] = str(annotation["_id"])
    annotation["task_id"] = str(annotation["task_id"])

    return render_template(
        "annotate.html",
        annotation=annotation,
        entity_metrics=json.dumps(entity_metrics, cls=MongoJSONEncoder),
        graph_data=json.dumps(graph_data, cls=MongoJSONEncoder),
        mode=session.get("mode", "light"),
    )


# ---------- Interaction Logging ----------


@app.route("/api/log_interactions", methods=["POST"])
@login_required
def log_interactions():
    """Batch-log annotator interactions."""
    data = request.get_json()
    events = data.get("events", [])
    if not events:
        return jsonify({"status": "ok", "logged": 0})

    server_time = datetime.now(timezone.utc).isoformat()
    docs = [
        {
            "username": session["username"],
            "sample_id": evt.get("sample_id"),
            "timestamp": evt.get("timestamp"),
            "event_type": evt.get("event_type"),
            "event_data": evt.get("event_data", {}),
            "server_time": server_time,
        }
        for evt in events
    ]
    mongo.db.interaction_logs.insert_many(docs)
    return jsonify({"status": "ok", "logged": len(docs)})


# ---------- Admin Routes ----------


@app.route("/admin")
@admin_required
def admin_dashboard():
    tasks = list(mongo.db.tasks.find())
    return render_template(
        "admin_dashboard.html", tasks=tasks, mode=session.get("mode", "light")
    )


@app.route("/admin/upload", methods=["GET", "POST"])
@admin_required
def admin_upload():
    if request.method == "POST":
        task_name = request.form.get("task_name")
        file = request.files.get("dataset_file")
        if not task_name or not file:
            flash("Task name and dataset file are required.", "danger")
            return redirect(url_for("admin_upload"))

        try:
            data = json.load(file)
        except Exception as e:
            flash("Failed to load JSON: " + str(e), "danger")
            return redirect(url_for("admin_upload"))

        # Accept both single object and array of objects
        if isinstance(data, dict):
            data = [data]

        task_id = mongo.db.tasks.insert_one({"name": task_name}).inserted_id

        for item in data:
            mongo.db.annotations.insert_one(
                {
                    "task_id": task_id,
                    "sample_id": str(ObjectId()),
                    "central_node": item.get("central_node", ""),
                    "query": item.get("query", ""),
                    "nodes": item.get("nodes", []),
                    "edges": item.get("edges", []),
                    "entity_annotations": {},
                    "slider_state": {"bc_threshold": 0, "calls_threshold": 0},
                    "notes": "",
                    "status": "Not Annotated",
                    "annotator": "",
                    "template": True,
                }
            )

        flash("Task uploaded successfully", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template("upload.html", mode=session.get("mode", "light"))


@app.route("/admin/view_annotations")
@admin_required
def admin_view_annotations():
    annotations = list(mongo.db.annotations.find())
    return render_template(
        "admin_annotations.html",
        annotations=annotations,
        mode=session.get("mode", "light"),
    )


@app.route("/admin/view_interactions")
@admin_required
def admin_view_interactions():
    sample_id = request.args.get("sample_id")
    username = request.args.get("username")
    query = {}
    if sample_id:
        query["sample_id"] = sample_id
    if username:
        query["username"] = username
    interactions = list(
        mongo.db.interaction_logs.find(query).sort("timestamp", 1).limit(5000)
    )
    return render_template(
        "admin_interactions.html",
        interactions=interactions,
        mode=session.get("mode", "light"),
    )


@app.route("/admin/trajectory")
@admin_required
def admin_trajectory():
    pipeline = [
        {"$match": {"event_type": {"$in": [
            "slider_move", "phase_enter_entity_edit", "phase_back_to_sliders",
            "session_start",
        ]}}},
        {"$group": {"_id": {"username": "$username", "sample_id": "$sample_id"}}},
        {"$sort": {"_id.username": 1, "_id.sample_id": 1}},
    ]
    pairs = list(mongo.db.interaction_logs.aggregate(pipeline))
    sessions = [
        {"username": p["_id"]["username"], "sample_id": p["_id"]["sample_id"]}
        for p in pairs
    ]
    return render_template(
        "admin_trajectory.html",
        sessions=sessions,
        mode=session.get("mode", "light"),
    )


@app.route("/api/admin/trajectory_data")
@admin_required
def api_trajectory_data():
    username = request.args.get("username")
    sample_id = request.args.get("sample_id")
    if not username or not sample_id:
        return jsonify({"error": "username and sample_id required"}), 400
    events = list(
        mongo.db.interaction_logs.find(
            {
                "username": username,
                "sample_id": sample_id,
                "event_type": {"$in": [
                    "slider_move", "phase_enter_entity_edit",
                    "phase_back_to_sliders", "session_start", "session_end",
                ]},
            }
        ).sort("timestamp", 1)
    )
    for e in events:
        e["_id"] = str(e["_id"])
    return jsonify({"events": events})


@app.route("/admin/manage_users", methods=["GET", "POST"])
@admin_required
def manage_users():
    if request.method == "POST":
        username = request.form.get("username")
        password = request.form.get("password")
        role = request.form.get("role", "annotator")
        if not username or not password:
            flash("Username and password are required", "danger")
            return redirect(url_for("manage_users"))
        hashed_pw = generate_password_hash(password)
        mongo.db.users.insert_one(
            {"username": username, "password": hashed_pw, "role": role}
        )
        flash("User created", "success")
        return redirect(url_for("manage_users"))

    users = list(mongo.db.users.find())
    return render_template(
        "manage_users.html", users=users, mode=session.get("mode", "light")
    )


@app.route("/admin/manage_users/upgrade/<user_id>")
@admin_required
def upgrade_user(user_id):
    mongo.db.users.update_one({"_id": ObjectId(user_id)}, {"$set": {"role": "admin"}})
    flash("User upgraded to admin", "success")
    return redirect(url_for("manage_users"))


@app.route("/admin/manage_users/delete/<user_id>")
@admin_required
def delete_user(user_id):
    user_to_delete = mongo.db.users.find_one({"_id": ObjectId(user_id)})
    if user_to_delete and user_to_delete["username"] == session["username"]:
        flash("You cannot delete yourself", "danger")
        return redirect(url_for("manage_users"))
    mongo.db.users.delete_one({"_id": ObjectId(user_id)})
    flash("User deleted", "success")
    return redirect(url_for("manage_users"))


@app.route("/admin/manage_tasks/delete/<task_id>")
@admin_required
def delete_task(task_id):
    mongo.db.annotations.delete_many({"task_id": ObjectId(task_id)})
    mongo.db.tasks.delete_one({"_id": ObjectId(task_id)})
    flash("Task removed", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/export_annotations")
@admin_required
def export_annotations():
    annotations = list(mongo.db.annotations.find())
    output = io.StringIO()
    writer = csv.writer(output)
    header = [
        "_id", "sample_id", "task_id", "annotator", "central_node", "query",
        "entity_annotations", "slider_state", "notes", "status", "template",
    ]
    writer.writerow(header)
    for ann in annotations:
        writer.writerow([
            str(ann.get("_id", "")),
            ann.get("sample_id", ""),
            str(ann.get("task_id", "")),
            ann.get("annotator", ""),
            ann.get("central_node", ""),
            ann.get("query", ""),
            json.dumps(ann.get("entity_annotations", {}), cls=MongoJSONEncoder),
            json.dumps(ann.get("slider_state", {}), cls=MongoJSONEncoder),
            ann.get("notes", ""),
            ann.get("status", ""),
            str(ann.get("template", "")),
        ])
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=annotations.csv"},
    )


@app.route("/admin/export_interactions")
@admin_required
def export_interactions():
    interactions = list(mongo.db.interaction_logs.find().sort("timestamp", 1))
    for i in interactions:
        i["_id"] = str(i["_id"])
    return Response(
        json.dumps(interactions, indent=2, cls=MongoJSONEncoder),
        mimetype="application/json",
        headers={"Content-Disposition": "attachment;filename=interaction_logs.json"},
    )


@app.route("/toggle_theme")
def toggle_theme():
    current = session.get("mode", "light")
    session["mode"] = "dark" if current == "light" else "light"
    return redirect(request.referrer)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    app.run(debug=True, host=cfg["app"]["host"], port=cfg["app"]["port"])
