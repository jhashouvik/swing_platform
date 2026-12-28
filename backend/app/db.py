from datetime import datetime
from zoneinfo import ZoneInfo
from pymongo import MongoClient, DESCENDING
from .config import settings

_client = MongoClient(settings.mongodb_uri, serverSelectionTimeoutMS=5000)
_db = _client[settings.mongodb_database]
_recommendations = _db["daily_recommendations"]
_market_data = _db["daily_ohlcv"]

_recommendations.create_index([("as_of_date", DESCENDING), ("created_at", DESCENDING)])
_recommendations.create_index("run_id", unique=True)
_market_data.create_index([("symbol", 1), ("date", 1)], unique=True)


def india_today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).strftime("%Y-%m-%d")


def recommendation_for_date(as_of_date):
    doc = _recommendations.find_one({"as_of_date": as_of_date}, sort=[("created_at", DESCENDING)])
    if doc: doc.pop("_id", None)
    return doc


def save_recommendation_run(document: dict):
    # Reuse the latest same-day document so existing databases with historical
    # duplicate scan rows do not fail while creating a new unique index.
    existing = _recommendations.find_one({"as_of_date": document["as_of_date"]}, sort=[("created_at", DESCENDING)])
    if existing:
        _recommendations.update_one({"_id": existing["_id"]}, {"$set": document})
    else:
        _recommendations.insert_one(document)
    return recommendation_for_date(document["as_of_date"])


def save_backtest(run: dict, days: list[dict]):
    """Keep the latest backtest per strategy: one run summary and one document per signal date."""
    runs, daily = _db["backtest_runs"], _db["backtest_recommendations"]
    daily.create_index([("strategy", 1), ("signal_date", DESCENDING)])
    if days:
        daily.insert_many([{**day, "run_id": run["run_id"], "strategy": run["strategy"]} for day in days])
    runs.insert_one(dict(run))
    # Remove the previous run only after the new one is fully written.
    for collection in (runs, daily):
        collection.delete_many({"strategy": run["strategy"], "run_id": {"$ne": run["run_id"]}})


def latest_recommendations():
    doc = _recommendations.find_one(sort=[("as_of_date", DESCENDING), ("created_at", DESCENDING)])
    if not doc: return None
    doc.pop("_id", None)
    return doc
