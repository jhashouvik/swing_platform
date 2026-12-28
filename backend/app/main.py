from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from .db import latest_recommendations
from .daily_job import run_scan

app = FastAPI(title="NSE Swing Recommendation API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/recommendations/latest")
def get_latest():
    doc = latest_recommendations()
    if not doc:
        return {"recommendations": [], "message": "No scan has run yet."}
    return doc

@app.post("/api/recommendations/run")
def run_now():
    try:
        return run_scan()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))
