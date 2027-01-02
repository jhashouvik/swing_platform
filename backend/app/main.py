from pathlib import Path
from typing import Literal
import json
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from . import auth, auth_api, pnl
from .db import latest_recommendations, latest_simulation, clear_simulations, latest_market_snapshot
from .daily_job import run_scan
from .backtest import run_backtest
from .market.indices import index_quotes
from .intelligence.live import market_intelligence
from .db import latest_global_briefing
from .tracker import build_tracker, signal_cutoff, use_published_picks
from .scan_manager import start_task, get_state, request_cancel, forget_result
from .simulation import SimulationRequest, live_simulation, run_simulation
from .market.calendar import HOLIDAYS, buy_day_range, check_buy_day, is_news_hours, is_tracker_hours

app = FastAPI(title="NSE Swing Recommendation API", version="0.3.0", docs_url=None, redoc_url=None, openapi_url=None)
app.middleware("http")(auth_api.require_login)  # added before CORS, so refusals still carry CORS headers
app.add_exception_handler(auth.AuthError, auth_api.auth_error)
app.include_router(auth_api.router)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"]
                   + [o.strip().rstrip("/") for o in settings.frontend_origins.split(",") if o.strip()], allow_methods=["GET", "POST"], allow_headers=["*"])


@app.get("/health")
def health(): return {"status": "ok"}


@app.get("/api/recommendations/latest")
def get_latest():
    doc = latest_recommendations()
    if not doc:
        return {"recommendations": [], "message": "No scan has run yet."}
    return {**doc, "signal_date": signal_cutoff(doc)}


@app.get("/api/indices")
def get_indices():
    if is_tracker_hours():
        return index_quotes()
    snapshot = latest_market_snapshot() or {}
    return snapshot.get("indices") or {"items": [], "updated_at": snapshot.get("updated_at"), "cached": True}


@app.get("/api/intelligence")
def get_intelligence():
    if is_news_hours():
        return market_intelligence()
    snapshot = latest_market_snapshot() or {}
    return snapshot.get("intelligence") or {
        "global": {"mood": "unavailable", "points": 0, "factors": []},
        "headlines": [], "news": {"label": "Cached data unavailable"},
        "updated_at": snapshot.get("updated_at"), "cached": True,
    }


@app.get("/api/intelligence/briefing")
def get_global_briefing():
    return latest_global_briefing() or {
        "available": False,
        "message": "The first daily briefing is scheduled for 08:00 AM IST.",
    }


@app.get("/api/tracker")
def get_tracker():
    if is_tracker_hours():
        return {**build_tracker(), "live": True}
    saved = (latest_market_snapshot() or {}).get("tracker")
    # Nothing saved yet (for example just after an upgrade): work it out rather than show zeros.
    return {**saved, "market_open": False, "cached": True} if saved else build_tracker()


@app.get("/api/backtest/latest")
def get_latest_backtest():
    path = Path("data/latest_backtest.json")
    if not path.exists(): return {"available": False, "message": "Run the historical backtest to populate this tab."}
    report = json.loads(path.read_text())
    try:
        return use_published_picks(report, build_tracker()["items"])
    except Exception as exc:  # still show the simulation if MongoDB or Yahoo is unavailable
        print(f"Could not add published picks to the backtest: {exc}")
        return report


@app.get("/api/tasks/status")
def task_status(request: Request):
    state = get_state()
    if state["task"] == "simulation" and state.get("owner") != request.state.user["username"]:
        # Another person's simulation is private.
        return {**state, "running": False, "status": "idle", "result": None, "error": None, "message": "Ready"}
    return state


@app.post("/api/recommendations/run", status_code=202)
def run_now():
    state = start_task("scan", run_scan)
    if not state["accepted"]: raise HTTPException(status_code=409, detail="A scan or backtest is already running.")
    return state


@app.post("/api/backtest/run", status_code=202)
def backtest_now():
    state = start_task("backtest", run_backtest)
    if not state["accepted"]: raise HTTPException(status_code=409, detail="A scan or backtest is already running.")
    return state


Mode = Literal["forward", "replay"]


@app.get("/api/pnl")
def get_pnl(request: Request):
    """The signed-in person's booked profit and loss, sale by sale."""
    return {"trades": pnl.history(request.state.user["username"])}


@app.get("/api/simulation/calendar")
def simulation_calendar():
    earliest, latest = buy_day_range()
    return {"earliest": earliest.isoformat(), "latest": latest.isoformat(),
            "holidays": {day.isoformat(): name for day, name in HOLIDAYS.items()}}


def _owners(request):
    """Whose saved simulations this person sees. Ones from before logins belong to the first admin."""
    name = request.state.user["username"]
    return [name, None] if name == settings.admin_username.strip().lower() else [name]


@app.get("/api/simulation/latest")
def get_latest_simulation(request: Request, mode: Mode = "forward"):
    return latest_simulation(mode, _owners(request)) or {"available": False}


@app.get("/api/simulation/live")
def get_live_simulation(request: Request):
    """The running forward simulation at current prices, during market hours. Not saved."""
    saved = latest_simulation("forward", _owners(request))
    return live_simulation(saved, request.state.user["username"]) if saved else {"live": False}


def _start_simulation(simulation, request):
    name = request.state.user["username"]
    state = start_task("simulation", lambda progress_callback: run_simulation(simulation, progress_callback, name), owner=name)
    if not state["accepted"]: raise HTTPException(status_code=409, detail="A scan, backtest or paper trade is already running. Try again in a few minutes.")
    return state


@app.post("/api/simulation/run", status_code=202)
def simulate_now(body: SimulationRequest, request: Request):
    if body.start_date:  # a new forward run may not start at an opening that has passed
        try:
            check_buy_day(body.start_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return _start_simulation(body, request)


@app.post("/api/simulation/update", status_code=202)
def update_simulation(request: Request):
    """Move the saved forward run on, with the settings and first buy day it started with."""
    saved = latest_simulation("forward", _owners(request))
    if not saved:
        raise HTTPException(status_code=404, detail="There is no saved paper trade to update.")
    return _start_simulation(SimulationRequest(**saved["request"]), request)


def _mine_is_running(request):
    state = get_state()
    return state["running"] and state["task"] == "simulation" and state.get("owner") == request.state.user["username"]


@app.post("/api/simulation/cancel")
def cancel_simulation(request: Request):
    return {"cancelled": _mine_is_running(request) and request_cancel("simulation")}


@app.post("/api/simulation/clear")
def clear_simulation(request: Request, mode: Mode = "forward"):
    if _mine_is_running(request):
        raise HTTPException(status_code=409, detail="Cancel the running paper trade first.")
    clear_simulations(mode, _owners(request))
    forget_result("simulation", request.state.user["username"])
    return {"cleared": True}
