# Agentic NSE Swing Recommendation Platform
# This is test doc for feature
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
The scanner refreshes the symbol CSV with current NIFTY 500 constituents before scanning. Historical backtests apply current constituents to past dates, not point-in-time membership, so survivorship bias remains.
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

The cron container refreshes the global market briefing daily at 08:00 Asia/Kolkata and runs the scan every weekday at 16:15 Asia/Kolkata. It uses the container timezone configured in Dockerfile. To run once manually:
```bash
docker compose run --rm worker python -m app.daily_job
```

## API
- `GET /health`
- `GET /api/recommendations/latest`
- `GET /api/intelligence/briefing` (latest daily global market briefing)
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

The backtest estimates round-trip costs using `BACKTEST_ROUND_TRIP_COST_BPS` (default 50 bps); replace this with broker-specific fees and slippage. It enforces the configured concurrent-position and capital limits and reports chronological 60/20/20 train/validation/test metrics. The historical universe uses current constituents, so survivorship bias remains. This baseline is not a validated profitable strategy; ranking scores are heuristic, not probabilities of profit.

## Strategy selection

`STRATEGY` in `.env` selects the rules used by both the live scan and the backtest.

| Name | Idea | Exit |
|---|---|---|
| `momentum` (default) | Original trend and volume filter | +3% / -2%, 4 sessions |
| `pullback` | Sharp 2-day dip in a long-term uptrend | Bounce above 5-day average, 2.5 ATR stop, 7 sessions |
| `breakout` | 20-day high on volume, outperforming NIFTY | 4 ATR target, 2 ATR stop, 15 sessions |

`pullback` and `breakout` are experimental and have not been validated on market data. Compare them first:

```bash
docker compose run --rm backend python -m app.research
```

Stops fill at the open on a gap, so a loss can exceed the planned risk. These strategies use current index members, so results are optimistic (survivorship bias).

## Recent and open trades

The backtest tab lists the last 10 trading sessions with each pick's status (waiting for entry, holding, target hit, stop hit, sold). Performance totals include a signal only after its full holding period has passed, so quick stop-outs from the last few days do not skew them.

## Dates and the Tracker

- A set of picks is built from one day's closing prices (the signal date) and is meant for the next session. One set is published per signal date and never overwritten. The worker runs at 16:15 IST on weekdays.
- The **Tracker** tab follows every saved pick: bought only if the next open is inside the entry zone, then target, stop or time limit. If both target and stop fall inside one daily candle, the stop is assumed.
- The tracker is not an alerting or order system and prices can be delayed. Place stop and target orders with your broker.
- The tracker uses the levels on the card. The backtest sets target and stop from the actual fill price, so its levels differ slightly.

## Market intelligence

- **Global cues:** US and Asian indices, Brent crude, USD/INR, US VIX, US 10-year yield and gold. Shown for context; they do not change stock scores.
- **Stock news:** Google News headlines from the last 7 days, scored by the OpenRouter model (keyword matching without a key).
- **Daily global briefing:** a sub-100-word investor summary of global markets, geopolitics and policy news, refreshed at 08:00 Asia/Kolkata and expandable to source headlines.
- **Results dates:** from Yahoo, which can be missing or wrong.
- With `INTELLIGENCE_FILTER=true`, shortlisted stocks with negative news or results within 7 days are left out.

The backtest does not include news or results filtering, because historical values are not stored. Its effect is unproven until you compare live results over time. FII/DII flows are not included.

## Self-learning

Each backtest, and a weekly job on Saturday 08:00, retrains a small model on every past signal: which setups made or lost money. It is compared with the current ranking on the latest quarter of dates, which it did not train on. It ranks live picks only if it gains at least 0.1 percentage points per trade over 200 or more trades, with a t-statistic of 2 or more. Otherwise picks stay as before. Each run is stored in `learning_models`.

It only re-orders stocks that already pass the rules. It does not create new rules, and it cannot make a losing strategy profitable by itself. Repeated weekly checks on overlapping data make a lucky pass more likely over time, so compare live results in the Tracker too.

To run it now: `docker compose run --rm backend python -m app.learning.retrain`

## Target and stop on the same day

A daily candle does not show which was reached first. For the last 59 days the backtest and Tracker check 5-minute bars. For older days, or when that data is missing, the stop is assumed, so older results lean cautious.

## Automatic refresh and stored data

With Docker running, the worker records data every 15 minutes from 09:00 to 15:45 IST on trading days and runs the daily scan at 16:15. An open tracker and the index values refresh about every minute during market hours, and global cues and headlines every hour from 08:00 to 16:00;

| Collection | Content |
|---|---|
| `daily_recommendations` | Published picks with their features, news and results date |
| `trade_outcomes` | Finished trades with what was known at pick time |
| `pick_snapshots` | Daily status and price of each active pick |
| `market_snapshots` | Daily indices, global cues, market news and sentiment |
| `backtest_runs`, `backtest_recommendations`, `learning_models` | Each backtest and training run (weekly or manual) |

The learning model currently trains on rebuilt price history only. The stored live data is for later analysis.

## Deploy on Railway

Create three services from this repository. MongoDB stays on Atlas.

| Service | Root directory | Start command | Public domain | Extra variables |
|---|---|---|---|---|
| backend | `/backend` | (from Dockerfile) | yes, port 8000 | `PORT=8000`, `FRONTEND_ORIGINS=https://<frontend domain>` |
| worker | `/backend` | `sh worker.sh` | no | `JOB_LOG=/proc/1/fd/1` |
| frontend | `/frontend` | (from Dockerfile) | yes, port 5173 | `PORT=5173`, `VITE_API_URL=https://<backend domain>` |

Backend and worker both need the OpenRouter, MongoDB and trading variables from `.env.example`. Redeploy the frontend after changing `VITE_API_URL`.

The API has no login, so anyone with the address can start scans and backtests. The saved backtest report is lost on redeploy; run the backtest again.

## Invest simulation

The **Simulation** tab moves paper money through the picks. It has two modes.

- **Start from a date:** pick a first buy day that has not opened yet (the calendar blocks passed openings,
  weekends and NSE holidays). It buys with the picks saved from the close before that day, waits until they
  exist, and only uses sets that were saved before the open. Press **Update** after a close to move it on.
- **Replay past days:** history over the latest sessions. Days without saved picks are rebuilt from past prices.

The holiday list is in `backend/app/market/calendar.py`; extend it when NSE publishes a new year.

- Buys at the open, only inside the pick's entry range, in whole shares.
- Sells at the target, the stop or the end of the holding period; the money is used again from the next session.
- Charges: brokerage per order (20 by default), STT, exchange and SEBI fees, stamp duty, GST, a 15.34
  depository charge per sale, and slippage. Tax on profit is estimated at 20.8%.


**Cancel** stops a running simulation and **Clear** deletes the saved result. The picks used to buy on a day come
from the previous trading day's close. A pick that opens outside its range is skipped, not carried over.

## Login and users

Every `/api` route needs a sign-in; `/health` stays open. Set these on the **backend** service:

```
ADMIN_USERNAME=admin
ADMIN_PASSWORD=<8 or more characters>
```

The first admin is created from them at the first sign-in. Changing the variable later does not change an
existing password; use **Admin > Change your password**.

- **Admin:** everything, including Run scan, Run backtest, users and login history.
- **User:** views the dashboard and runs their own simulation.
- Five wrong passwords lock that username for 15 minutes. Sessions last 7 days.


## Centralized market-data cache

The backend uses a shared MongoDB cache (market_cache) so separate API and worker processes can reuse identical provider results. market_cache_locks provides a distributed lease per cache key so concurrent triggers wait for the first fetch instead of issuing duplicate provider calls.

Three cache layers are used:

1. **Live market data:** index quotes and intraday bars are shared across processes with short freshness windows.
2. **Daily historical OHLCV:** batched Yahoo EOD downloads are cached by symbol set, period, adjustment mode and NSE session (intraday vs settled EOD).
3. **Derived data:** market sentiment/indicators, global intelligence, per-company news/results checks and AI explanations are reused for the same signal date.

Cache expiry is managed by MongoDB TTL indexes. Backtests and learning remain callable; when they request the same OHLCV batch they can reuse the historical cache. Cache misses still call the configured provider. If MongoDB is unavailable, cache operations currently fail rather than silently issuing uncoordinated duplicate provider requests.

## AI second opinion (`ANALYSIS_MODE`)

The scan, score, ranking and price levels are always calculated in Python. This setting adds an LLM risk review of the shortlist.

| Value | Effect |
|---|---|
| `python` (default) | No review. The LLM is still used, as before, for news scoring and the one-line explanation. |
| `shadow` | A two-sentence AI note explains the market score. Each pick gets a verdict (pass, caution, reject) that is stored and shown. Picks do not change. |
| `llm` | A rejection removes the pick and the next ranked stock takes its place. Order, entry, target and stop never change. |

A rejection counts only if its confidence is medium or high and it cites a risk flag or headline that was supplied. If the model cannot be reached, the pick is kept and marked as not reviewed. If it rejects many, fewer than `MAX_RECOMMENDATIONS` may be published.

Set the variable on both the backend and the worker, with `OPENROUTER_API_KEY`. It applies from the next published scan.

This has not been shown to improve results: an LLM review cannot be backtested fairly. Start with `shadow`, and after enough trades have closed run `python -m app.ai_report` to compare outcomes by verdict before using `llm`.

## Selling rules research (branch `feature/dynamic-exit`)

Compares the fixed holding period with selling rules that follow the price and market. Same entries, momentum strategy. It changes nothing in the live app.

```
docker compose build backend
docker compose run --rm -e MONGODB_URI=mongodb://mongo:27017 backend python -m app.exit_research
```

| Row | Rule added to the usual target, stop and 4 days |
|---|---|
| protect gain | Once up 1.5%, the stop moves to the buy price |
| trend break | A close below the 9-day average sells at the next open |
| weak market | When market mood is bearish, the stop tightens to 1% |
| hold winners | A rising winner is held up to 8 days, stop at the buy price |
| all together | All four |

Results go to `backend/data/exit_comparison.csv`. News-based selling is not included because it cannot be backtested fairly.

### Slower momentum test

```
docker compose build backend
docker compose run --rm -e MONGODB_URI=mongodb://mongo:27017 backend python -m app.momentum_research
```

Monthly: hold the 20 strongest NIFTY 500 stocks by 6 and 12 month return, or cash when NIFTY 50 is below its 200-day average. The table compares it with NIFTY 50 and with the average NIFTY 500 stock. The NIFTY 50 figure leaves out dividends, and using today's stock list for past years flatters the strategy.


### Sector, crossover, liquidity and price action test

```
docker compose run --rm -e MONGODB_URI=mongodb://mongo:27017 backend python -m app.factor_research
```

Compares the live momentum rules with and without a sector-strength filter, with a 5 crore liquidity minimum, plus entries for a 20-day average crossover and a breakout above the 20-day high. Sectors come from the exchange's NIFTY 500 list.
