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


def recommendation_history(limit=60):
    cursor = _recommendations.find({}, {"_id": 0}).sort([("as_of_date", DESCENDING), ("created_at", DESCENDING)])
    return list(cursor.limit(limit))


def save_recommendation_run(document: dict):
    """One set per signal date. A published set is never overwritten."""
    key = {"signal_date": document["signal_date"]}
    _recommendations.update_one(key, {"$setOnInsert": document}, upsert=True)
    return _recommendations.find_one(key, {"_id": 0})


def saved_outcomes():
    # Stop-loss results saved before 5-minute checking (rules < 2) are worked out again.
    query = {"$or": [{"status": {"$ne": "stop_loss"}}, {"rules": 2}]}
    return {(d["signal_date"], d["symbol"]): d for d in _db["trade_outcomes"].find(query, {"_id": 0})}


def save_outcomes(items: list[dict]):
    for item in items:
        _db["trade_outcomes"].replace_one({"signal_date": item["signal_date"], "symbol": item["symbol"]},
                                          {**item, "rules": 2}, upsert=True)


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


def save_model(document: dict):
    _db["learning_models"].insert_one(dict(document))


def latest_model(strategy: str):
    """The newest training run. If it did not pass its check, no model is used."""
    return _db["learning_models"].find_one({"strategy": strategy}, {"_id": 0}, sort=[("created_at", DESCENDING)])


def save_pick_snapshots(day: str, updated_at: str, items: list[dict]):
    """One record per pick per day; later runs on the same day replace it."""
    for item in items:
        key = {"date": day, "signal_date": item["signal_date"], "symbol": item["symbol"]}
        _db["pick_snapshots"].replace_one(key, {**item, **key, "updated_at": updated_at}, upsert=True)


def save_market_snapshot(document: dict):
    _db["market_snapshots"].replace_one({"date": document["date"]}, dict(document), upsert=True)


def save_simulation(report: dict):
    _db["simulations"].insert_one(dict(report))


def latest_simulation(mode: str, owners: list):
    return _db["simulations"].find_one({"mode": mode, "owner": {"$in": owners}}, {"_id": 0},
                                       sort=[("created_at", DESCENDING)])


def clear_simulations(mode: str, owners: list):
    # Records saved before there were two modes have no mode; remove those too.
    _db["simulations"].delete_many({"mode": {"$in": [mode, None]}, "owner": {"$in": owners}})


def replace_pnl_days(owner: str, start: str, end: str, trades: list):
    _db["pnl_trades"].delete_many({"owner": owner, "date": {"$gte": start, "$lte": end}})
    if trades:
        _db["pnl_trades"].insert_many([{**trade, "owner": owner} for trade in trades])


def pnl_trades(owner: str):
    return list(_db["pnl_trades"].find({"owner": owner}, {"_id": 0, "owner": 0}).sort("date", 1))


def simulation_owners():
    return _db["simulations"].distinct("owner", {"mode": "forward"}) + (
        [None] if _db["simulations"].find_one({"mode": "forward", "owner": None}) else [])


def latest_recommendations():
    doc = _recommendations.find_one(sort=[("as_of_date", DESCENDING), ("created_at", DESCENDING)])
    if not doc: return None
    doc.pop("_id", None)
    return doc



def save_global_briefing(document: dict):
    """Keep one published global market briefing per India calendar date."""
    _db["global_market_briefings"].replace_one(
        {"date": document["date"]}, dict(document), upsert=True
    )


def latest_global_briefing():
    return _db["global_market_briefings"].find_one(
        {}, {"_id": 0}, sort=[("date", DESCENDING), ("updated_at", DESCENDING)]
    )



def latest_market_snapshot():
    """Most recent scheduled market snapshot, used to serve cached values between refresh windows."""
    return _db["market_snapshots"].find_one(
        {}, {"_id": 0}, sort=[("updated_at", DESCENDING)]
    )
