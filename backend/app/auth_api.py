"""Sign-in routes, and the gate in front of every other /api route."""
from typing import Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from . import auth

router = APIRouter(prefix="/api")

# Only an admin may call these: they manage accounts or spend the shared OpenRouter credit.
ADMIN_PATHS = ("/api/admin/", "/api/recommendations/run", "/api/backtest/run")


def bearer(request):
    header = request.headers.get("authorization", "")
    return header[7:] if header.lower().startswith("bearer ") else ""


async def require_login(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path != "/api/auth/login":
        user = auth.user_for_token(bearer(request))
        if not user:
            return JSONResponse({"detail": "Please sign in"}, status_code=401)
        if path.startswith(ADMIN_PATHS) and user["role"] != "admin":
            return JSONResponse({"detail": "Only an admin can do this"}, status_code=403)
        request.state.user = user
    return await call_next(request)


async def auth_error(request: Request, exc: auth.AuthError):
    return JSONResponse({"detail": str(exc)}, status_code=exc.status)


class Credentials(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=128)


class NewUser(Credentials):
    role: str = "user"


class UserChange(BaseModel):
    role: Optional[str] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, max_length=128)


class PasswordChange(BaseModel):
    current: str = Field(max_length=128)
    new: str = Field(max_length=128)


@router.post("/auth/login")
def sign_in(body: Credentials, request: Request):
    # Behind Railway the caller's address arrives in a header.
    ip = request.headers.get("x-real-ip") or (request.client.host if request.client else "")
    return auth.login(body.username, body.password, ip, request.headers.get("user-agent", ""))


@router.get("/auth/me")
def me(request: Request): return request.state.user


@router.post("/auth/logout")
def sign_out(request: Request):
    auth.logout(bearer(request))
    return {"ok": True}


@router.post("/auth/password")
def password(body: PasswordChange, request: Request):
    auth.change_password(request.state.user["username"], body.current, body.new, bearer(request))
    return {"ok": True}


@router.get("/admin/users")
def users(): return auth.list_users()


@router.post("/admin/users", status_code=201)
def create_user(body: NewUser):
    auth.add_user(body.username, body.password, body.role)
    return {"ok": True}


@router.post("/admin/users/{username}")
def change_user(username: str, body: UserChange, request: Request):
    auth.update_user(request.state.user["username"], username, body.role, body.active, body.password)
    return {"ok": True}


@router.get("/admin/logins")
def logins(): return auth.login_history()
