"""Turn the picks actually published (and those the checks removed) into training examples."""
from datetime import datetime

from ..config import settings
from ..tracker import CLOSED, IST, evaluate_pick, signal_cutoff


def live_signals(runs, prices, now, strategy):
    """Closed live trades, one set per signal date, in the same shape as the backtest's signals.

    `runs` is newest first. Sets published too late to have been bought are ignored.
    """
    from ..simulation import _published_in_time
    signals, seen = [], set()
    for document in runs:
        day = signal_cutoff(document)
        if day in seen or not _published_in_time(document, day):
            continue
        seen.add(day)
        for pick in document.get("recommendations", []) + document.get("removed_picks", document.get("ai_rejected", [])):
            if not pick.get("features") or pick.get("strategy", strategy) != strategy:
                continue
            result = evaluate_pick(pick, day, prices.get(pick["symbol"]), now, settings.holding_days)
            if result["status"] not in CLOSED or not result.get("final"):
                continue
            signals.append({
                "signal_date": day, "symbol": pick["symbol"], "features": pick["features"],
                "filled": True, "matured": True, "exit_date": result["exit_date"],
                "gross_pnl_pct": result["pnl_pct"] + settings.backtest_round_trip_cost_bps / 100,
            })
    return signals


def load_live_signals(strategy):
    from ..db import recommendation_history
    from ..market.provider import YahooEodProvider
    runs = recommendation_history(limit=1000)
    symbols = sorted({p["symbol"] for d in runs
                      for p in d.get("recommendations", []) + d.get("removed_picks", d.get("ai_rejected", []))
                      if p.get("features")})
    prices = YahooEodProvider().fetch_many(symbols, period="2y", auto_adjust=False) if symbols else {}
    return live_signals(runs, prices, datetime.now(IST), strategy)
