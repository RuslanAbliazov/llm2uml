"""Create the initial admin user."""
import os

import yaml
from pymongo import MongoClient
from werkzeug.security import generate_password_hash

with open("config.yml", "r", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)

mongo_uri = os.environ.get("MONGO_URI", cfg["mongodb"]["uri"])
client = MongoClient(mongo_uri)
db = client.get_default_database()

username = input("Admin username: ").strip()
password = input("Admin password: ").strip()

if db.users.find_one({"username": username}):
    print(f"User '{username}' already exists.")
else:
    db.users.insert_one(
        {
            "username": username,
            "password": generate_password_hash(password),
            "role": "admin",
        }
    )
    print(f"Admin user '{username}' created successfully.")
