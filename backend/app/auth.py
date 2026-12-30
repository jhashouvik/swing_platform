"""Accounts, sign-in sessions and login history.

Passwords are stored as salted scrypt hashes and session tokens as SHA-256 hashes, so
neither can be read back from the database. The first admin comes from the
ADMIN_USERNAME and ADMIN_PASSWORD settings; no password is kept in the code.
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from .config import settings

ROLES = ("admin", "user")
SESSION_DAYS = 7
MAX_FAILURES, FAILURE_WINDOW_MINUTES = 5, 15
MIN_PASSWORD = 8


class AuthError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _now():
    return datetime.now(timezone.utc)


def _db():
    from .db import _db as database  # imported late: connects to MongoDB on import
    return database


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    salt, _ = stored.split("$")
    return hmac.compare_digest(hash_password(password, bytes.fromhex(salt)), stored)


_DUMMY = hash_password("no-such-user")  # unknown names take as long to refuse as wrong passwords


def _clean_name(username):
    name = (username or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9._-]{3,32}", name):
        raise AuthError("Use 3 to 32 letters, numbers, dots, dashes or underscores for the username")
    return name


def _check_new_password(password):
    if len(password or "") < MIN_PASSWORD:
        raise AuthError(f"The password needs at least {MIN_PASSWORD} characters")


def public(user):
    return {"username": user["username"], "role": user["role"], "active": user["active"],
            "created_at": _iso(user.get("created_at"))}


def _iso(value):
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).isoformat()


def ensure_admin():
    """Create the configured admin once. A later password change is never overwritten."""
    users = _db()["users"]
    users.create_index("username", unique=True)
    if settings.admin_password and not users.find_one({"role": "admin", "active": True}):
        users.update_one({"username": _clean_name(settings.admin_username)},
                         {"$set": {"password": hash_password(settings.admin_password), "role": "admin", "active": True},
                          "$setOnInsert": {"created_at": _now()}}, upsert=True)


def _record(username, success, ip, agent, reason=""):
    _db()["login_history"].insert_one({"username": username[:64], "success": success, "reason": reason,
                                       "ip": ip[:64], "user_agent": agent[:200], "at": _now()})


def login(username, password, ip="", agent=""):
    ensure_admin()
    database = _db()
    name = (username or "").strip().lower()
    since = _now() - timedelta(minutes=FAILURE_WINDOW_MINUTES)
    failures = database["login_history"].count_documents(
        {"username": name[:64], "success": False, "reason": "wrong password", "at": {"$gte": since}})
    if failures >= MAX_FAILURES:
        _record(name, False, ip, agent, "locked")
        raise AuthError(f"Too many wrong tries. Wait {FAILURE_WINDOW_MINUTES} minutes and try again.", 429)
    user = database["users"].find_one({"username": name})
    correct = verify_password(password or "", user["password"] if user else _DUMMY)
    if not user or not correct or not user["active"]:
        _record(name, False, ip, agent, "account disabled" if user and correct else "wrong password")
        if not database["users"].find_one({}):
            raise AuthError("No admin account yet. Set ADMIN_PASSWORD on the backend and redeploy.", 503)
        raise AuthError("Wrong username or password", 401)
    token = secrets.token_urlsafe(32)
    database["sessions"].create_index("expires_at", expireAfterSeconds=0)
    database["sessions"].insert_one({"token": _digest(token), "username": name,
                                     "expires_at": _now() + timedelta(days=SESSION_DAYS)})
    _record(name, True, ip, agent)
    return {"token": token, "user": public(user)}


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def user_for_token(token):
    if not token:
        return None
    database = _db()
    session = database["sessions"].find_one({"token": _digest(token)})
    if not session:
        return None
    expires = session["expires_at"]
    if (expires if expires.tzinfo else expires.replace(tzinfo=timezone.utc)) <= _now():
        return None
    user = database["users"].find_one({"username": session["username"], "active": True})
    return public(user) if user else None


def logout(token):
    _db()["sessions"].delete_one({"token": _digest(token)})


def list_users():
    return [public(u) for u in _db()["users"].find().sort("username", 1)]


def add_user(username, password, role):
    name = _clean_name(username)
    _check_new_password(password)
    if role not in ROLES:
        raise AuthError("Role must be admin or user")
    users = _db()["users"]
    if users.find_one({"username": name}):
        raise AuthError("That username already exists", 409)
    users.insert_one({"username": name, "password": hash_password(password), "role": role,
                      "active": True, "created_at": _now()})


def update_user(actor, username, role=None, active=None, password=None):
    database = _db()
    user = database["users"].find_one({"username": username})
    if not user:
        raise AuthError("No such user", 404)
    if username == actor and (active is False or (role and role != "admin")):
        raise AuthError("You cannot disable your own account or remove your own admin role")
    changes = {}
    if role is not None:
        if role not in ROLES:
            raise AuthError("Role must be admin or user")
        changes["role"] = role
    if active is not None:
        changes["active"] = active
    if password is not None:
        _check_new_password(password)
        changes["password"] = hash_password(password)
    if changes:
        database["users"].update_one({"username": username}, {"$set": changes})
    if password is not None or active is False:
        database["sessions"].delete_many({"username": username})  # sign them out everywhere


def change_password(username, current, new, token):
    database = _db()
    user = database["users"].find_one({"username": username})
    if not verify_password(current or "", user["password"]):
        raise AuthError("The current password is wrong")
    _check_new_password(new)
    database["users"].update_one({"username": username}, {"$set": {"password": hash_password(new)}})
    database["sessions"].delete_many({"username": username, "token": {"$ne": _digest(token)}})


def login_history(limit=200):
    """Return each user's most recent successful login, newest first."""
    rows = _db()["login_history"].find(
        {"success": True}, {"_id": 0}
    ).sort("at", -1)
    latest = []
    seen = set()
    for row in rows:
        username = row.get("username")
        if not username or username in seen:
            continue
        seen.add(username)
        latest.append({
            "username": username,
            "last_active": _iso(row.get("at")),
            "ip": row.get("ip", ""),
            "user_agent": row.get("user_agent", ""),
        })
        if len(latest) >= limit:
            break
    return latest
