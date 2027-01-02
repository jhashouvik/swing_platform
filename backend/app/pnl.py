"""Profit and loss booked on each day, from sales in forward ("Start from a date") simulations.

Only picks that were shown before their buy day are traded there, so replays and rebuilt days never count.
A sale is kept after its run is replaced or cleared. For the days a newer run covers, that run's sales win.
"""
from .config import settings

FIELDS = ("symbol", "quantity", "price", "buy_price", "buy_date", "charges", "pnl", "reason")


def sales(report):
    return [{"date": e["date"], **{k: e.get(k) for k in FIELDS}}
            for e in report.get("events", []) if e.get("action") == "sell"]


def record(owner, report, replace=None):
    """Save a forward run's sales over the days it has worked through."""
    start, end = report.get("period_start"), report.get("period_end")
    if report.get("mode") != "forward" or report.get("live") or not owner or not start or not end:
        return
    if replace is None:
        from .db import replace_pnl_days as replace
    replace(owner, start, end, sales(report))


def _admin():
    return settings.admin_username.strip().lower()


def history(owner):
    from .db import latest_simulation, pnl_trades
    trades = pnl_trades(owner)
    if not trades:  # a run saved before this page existed
        saved = latest_simulation("forward", [owner, None] if owner == _admin() else [owner])
        if saved:
            record(owner, saved)
            trades = pnl_trades(owner)
    return trades


def update_all():
    """Move every unfinished forward run on, so sales appear without anyone pressing Update."""
    from .db import latest_simulation, simulation_owners
    from .simulation import SimulationRequest, run_simulation
    for owner in sorted({name or _admin() for name in simulation_owners()}):
        owners = [owner, None] if owner == _admin() else [owner]
        saved = latest_simulation("forward", owners)
        if not saved:
            continue
        if saved.get("complete"):
            record(owner, saved)
            continue
        # If the person starts or clears a run while this one is working, theirs stands.
        unchanged = lambda: (latest_simulation("forward", owners) or {}).get("created_at") == saved.get("created_at")
        try:
            run_simulation(SimulationRequest(**saved["request"]), lambda *a: None, owner, still_wanted=unchanged)
            print(f"P&L updated for {owner}")
        except Exception as exc:
            print(f"Could not update the simulation of {owner}: {exc}")


if __name__ == "__main__":
    update_all()
