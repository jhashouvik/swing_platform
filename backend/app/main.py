from pathlib import Path
from typing import Literal
import json
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .config import settings
from .db import latest_recommendations, latest_simulation, clear_simulations
from .daily_job import run_scan
from .backtest import run_backtest
from .market.indices import index_quotes
from .intelligence.live import market_intelligence
from .tracker import build_tracker, signal_cutoff, use_published_picks
from .scan_manager import start_task, get_state, request_cancel, forget_result
from .simulation import SimulationRequest, run_simulation
from .market.calendar import HOLIDAYS, buy_day_range, check_buy_day

app = FastAPI(title="NSE Swing Recommendation API", version="0.3.0")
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
def get_indices(): return index_quotes()


@app.get("/api/intelligence")
def get_intelligence(): return market_intelligence()


@app.get("/api/tracker")
def get_tracker():
    return build_tracker()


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
def task_status(): return get_state()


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


@app.get("/api/simulation/calendar")
def simulation_calendar():
    earliest, latest = buy_day_range()
    return {"earliest": earliest.isoformat(), "latest": latest.isoformat(),
            "holidays": {day.isoformat(): name for day, name in HOLIDAYS.items()}}


@app.get("/api/simulation/latest")
def get_latest_simulation(mode: Mode = "forward"):
    return latest_simulation(mode) or {"available": False}


def _start_simulation(request):
    state = start_task("simulation", lambda progress_callback: run_simulation(request, progress_callback))
    if not state["accepted"]: raise HTTPException(status_code=409, detail="A scan, backtest or simulation is already running.")
    return state


@app.post("/api/simulation/run", status_code=202)
def simulate_now(request: SimulationRequest):
    if request.start_date:  # a new forward run may not start at an opening that has passed
        try:
            check_buy_day(request.start_date)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
    return _start_simulation(request)


@app.post("/api/simulation/update", status_code=202)
def update_simulation():
    """Move the saved forward run on, with the settings and first buy day it started with."""
    saved = latest_simulation("forward")
    if not saved:
        raise HTTPException(status_code=404, detail="There is no saved simulation to update.")
    return _start_simulation(SimulationRequest(**saved["request"]))


@app.post("/api/simulation/cancel")
def cancel_simulation():
    return {"cancelled": request_cancel("simulation")}


@app.post("/api/simulation/clear")
def clear_simulation(mode: Mode = "forward"):
    if get_state()["running"] and get_state()["task"] == "simulation":
        raise HTTPException(status_code=409, detail="Cancel the running simulation first.")
    clear_simulations(mode)
    forget_result("simulation")
    return {"cleared": True}
