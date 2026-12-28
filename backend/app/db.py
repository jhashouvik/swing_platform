from pymongo import MongoClient, DESCENDING
from .config import settings

_client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
_db = _client[settings.mongodb_database]
_recommendations = _db["daily_recommendations"]
_market_data = _db["daily_ohlcv"]

_recommendations.create_index([("as_of_date", DESCENDING)])
_recommendations.create_index("run_id", unique=True)
_market_data.create_index([("symbol", 1), ("date", 1)], unique=True)

def save_recommendation_run(document: dict):
    _recommendations.update_one(
        {"run_id": document["run_id"]},
        {"$set": document},
        upsert=True
    )

def latest_recommendations():
    doc = _recommendations.find_one(sort=[("as_of_date", DESCENDING)])
    if not doc:
        return None
    doc.pop("_id", None)
    return doc
