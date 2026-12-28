from datetime import datetime
from zoneinfo import ZoneInfo
from pymongo import MongoClient, DESCENDING
from .config import settings

_client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
_db = _client[settings.mongodb_database]
_recommendations = _db["daily_recommendations"]
_market_data = _db["daily_ohlcv"]

_recommendations.create_index([("as_of_date", DESCENDING), ("created_at", DESCENDING)])
_recommendations.create_index("as_of_date", unique=True)
_market_data.create_index([("symbol", 1), ("date", 1)], unique=True)


def india_today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")


def recommendation_for_date(as_of_date):
    doc = _recommendations.find_one({"as_of_date": as_of_date})
    if doc: doc.pop("_id", None)
    return doc


def save_recommendation_run(document: dict):
    _recommendations.update_one({"as_of_date": document["as_of_date"]}, {"$setOnInsert": document}, upsert=True)
    return recommendation_for_date(document["as_of_date"])


def latest_recommendations():
    doc = _recommendations.find_one(sort=[("as_of_date", DESCENDING), ("created_at", DESCENDING)])
    if not doc: return None
    doc.pop("_id", None)
    return doc
