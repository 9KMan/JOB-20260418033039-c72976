from pymongo import MongoClient
from typing import Optional
import os

_mongo_client: Optional[MongoClient] = None


def get_mongo_client() -> MongoClient:
    global _mongo_client

    if _mongo_client is None:
        mongo_url = os.getenv("MONGODB_URL", "mongodb://localhost:27017")
        db_name = os.getenv("MONGODB_DB", "pnconnect")
        _mongo_client = MongoClient(mongo_url)

    return _mongo_client


def get_collection(collection_name: str):
    client = get_mongo_client()
    db_name = os.getenv("MONGODB_DB", "pnconnect")
    return client[db_name][collection_name]


def init_mongo():
    client = get_mongo_client()
    db_name = os.getenv("MONGODB_DB", "pnconnect")
    db = client[db_name]

    db.documents.create_index("source_id")
    db.documents.create_index("source_provider")
    db.documents.create_index([("created_at", -1)])

    db.webhook_events.create_index("provider")
    db.webhook_events.create_index("received_at")

    db.users.create_index("provider")
    db.users.create_index("email")