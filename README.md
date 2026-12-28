# Agentic NSE Swing Recommendation Platform

Local Docker starter using FastAPI, LangGraph, OpenRouter, MongoDB, cron and React.

## What it does
- Downloads daily OHLCV for the symbols in `backend/data/nifty500_symbols.csv` using a prototype Yahoo Finance adapter.
- Calculates indicators with `pandas-ta-classic` (`pandas_ta_classic` import namespace).
- Applies deterministic swing filters and ranks candidates in Python.
- Uses a LangGraph workflow to coordinate analysis and OpenRouter to write concise explanations.
- Saves daily recommendation documents in MongoDB.
- Serves recommendations through FastAPI.
- Includes a React dashboard with cards matching the supplied example.

## Important
The included universe CSV is a tiny sample, not the complete NIFTY 500. Populate it with current constituents before scanning.
Yahoo Finance via yfinance is unofficial and should be treated as development/test data only. For production, replace the adapter with a licensed NSE market-data provider and verify redistribution, delay, adjustment and corporate-action semantics.
The system is research/paper-trading only. No order placement is implemented. Targets are hypotheses, not guaranteed returns. Backtest with point-in-time constituents, costs, slippage, circuit/limit constraints and paper trade before using capital.

## Configure
Copy `.env.example` to `.env`. The deterministic scanner works without an OpenRouter key; add `OPENROUTER_API_KEY` if you want LLM-generated explanations. Choose a currently available model in `OPENROUTER_MODEL` if using OpenRouter. Docker Compose points the app to its MongoDB service automatically.

## Run locally with Docker
```bash
docker compose up --build
```
- React dashboard: http://localhost:5173
- API docs: http://localhost:8001/docs
- API health: http://localhost:8001/health

Smoke-test from PowerShell:
```powershell
Invoke-RestMethod http://localhost:8001/health
Invoke-RestMethod http://localhost:8001/api/recommendations/latest
```
To test a full scan, use the dashboard's **Run scan** button or:
```powershell
Invoke-RestMethod -Method Post http://localhost:8001/api/recommendations/run
```
This requests live Yahoo Finance data and stores results in MongoDB; it is not an automated test suite.

The cron container runs the scan every weekday at 16:15 Asia/Kolkata. It uses the container timezone configured in Dockerfile. To run once manually:
```bash
docker compose run --rm worker python -m app.daily_job
```

## API
- `GET /health`
- `GET /api/recommendations/latest`
- `POST /api/recommendations/run` (manual scan)

## Strategy baseline
- Universe: NIFTY 500 (user-provided current constituent CSV)
- Holding period: up to 4 trading sessions
- Target: +3% from planned entry
- Stop: -2% from planned entry
- Capital: ₹100,000
- Maximum allocation per position: 25% of capital
- Planned risk budget: 0.5% of capital per trade
- Candidate count: up to 4; fewer are returned if fewer pass filters.

This baseline is not a validated profitable strategy. Ranking scores are heuristic, not probabilities of profit.
