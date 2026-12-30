"""Shared Mongo-backed cache for market data, OHLCV and derived analytics.

The Mongo lease prevents separate API/worker processes from fetching the same key
at the same time. Cache documents are small and independently keyed.
"""
import hashlib
import json
import time
import uuid
from datetime import datetime, timedelta, timezone

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError

from ..db import _db

_cache = _db["market_cache"]
_locks = _db["market_cache_locks"]
_cache.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
_locks.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)


def _key(layer, key):
    raw = json.dumps([layer, key], sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def get(layer, key):
    doc = _cache.find_one({"_id": _key(layer, key), "expires_at": {"$gt": datetime.now(timezone.utc)}})
    return doc.get("value") if doc else None


def put(layer, key, value, ttl_seconds):
    now = datetime.now(timezone.utc)
    _cache.replace_one(
        {"_id": _key(layer, key)},
        {"_id": _key(layer, key), "layer": layer, "key": key, "value": value,
         "created_at": now, "expires_at": now + timedelta(seconds=ttl_seconds)},
        upsert=True,
    )
    return value


def get_or_load(layer, key, loader, ttl_seconds, wait_seconds=30):
    """Return cached data or perform one cross-process load for this cache key."""
    cached = get(layer, key)
    if cached is not None:
        return cached

    lock_key, token = _key(layer, key), str(uuid.uuid4())
    deadline = time.monotonic() + wait_seconds
    acquired = False
    while time.monotonic() < deadline:
        now = datetime.now(timezone.utc)
        try:
            lock = _locks.find_one_and_update(
                {"_id": lock_key, "$or": [{"expires_at": {"$lte": now}}, {"expires_at": {"$exists": False}}]},
                {"$set": {"token": token, "expires_at": now + timedelta(seconds=600)}},
                upsert=True, return_document=ReturnDocument.AFTER,
            )
            acquired = bool(lock and lock.get("token") == token)
        except DuplicateKeyError:
            acquired = False
        if acquired:
            break
        cached = get(layer, key)
        if cached is not None:
            return cached
        time.sleep(0.25)

    if not acquired:
        # Avoid a duplicate provider call when another process is still filling the cache.
        cached = get(layer, key)
        if cached is not None:
            return cached
        raise TimeoutError(f"Timed out waiting for shared market cache: {layer}")

    try:
        cached = get(layer, key)
        if cached is not None:
            return cached
        value = loader()
        ttl = ttl_seconds(value) if callable(ttl_seconds) else ttl_seconds
        return put(layer, key, value, ttl)
    finally:
        _locks.delete_one({"_id": lock_key, "token": token})
