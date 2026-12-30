"""Record pick status and market context without anyone opening the dashboard: python -m app.monitor"""
from datetime import datetime

from .db import latest_recommendations, save_market_snapshot, save_pick_snapshots
from .intelligence.live import market_intelligence
from .market.indices import index_quotes
from .tracker import IST, build_tracker


def run_monitor():
    now = datetime.now(IST)
    day = now.strftime("%Y-%m-%d")
    # Also stores finished trades in trade_outcomes.
    tracker = build_tracker(max_age_seconds=0)
    active = [i for i in tracker["items"] if i["status"] in ("waiting", "open", "exit_due") or i.get("exit_date") == day
              or i.get("entry_date") == day]
    save_pick_snapshots(day, now.isoformat(), active)
    snapshot = {"date": day, "updated_at": now.isoformat()}
    for name, read in (("indices", index_quotes), ("intelligence", market_intelligence)):
        try:
            snapshot[name] = read()
        except Exception as exc:  # one source failing must not lose the rest
            print(f"Could not record {name}: {exc}")
    snapshot["sentiment"] = (latest_recommendations() or {}).get("market_sentiment")
    save_market_snapshot(snapshot)
    print(f"{now:%Y-%m-%d %H:%M} recorded {len(active)} picks")


if __name__ == "__main__":
    run_monitor()
