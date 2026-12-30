"""Did the AI verdicts mean anything? Run: python -m app.ai_report

Follows every reviewed pick, including those the AI removed, with the same rules as the tracker.
"""
from collections import defaultdict
from datetime import datetime

from .config import settings
from .db import recommendation_history
from .market.provider import YahooEodProvider
from .tracker import IST, evaluate_pick, signal_cutoff, summarise


def by_verdict(runs, prices, now):
    groups = defaultdict(list)
    for doc in runs:
        date = signal_cutoff(doc)
        for pick in doc.get("recommendations", []) + doc.get("ai_rejected", []):
            review = pick.get("ai_review") or {}
            if review.get("status") == "reviewed":
                groups[review["verdict"]].append(
                    evaluate_pick(pick, date, prices.get(pick["symbol"]), now, settings.holding_days))
    return {verdict: summarise(items) for verdict, items in groups.items()}


def main():
    runs = recommendation_history(limit=250)
    symbols = sorted({p["symbol"] for d in runs for p in d.get("recommendations", []) + d.get("ai_rejected", [])
                      if p.get("ai_review")})
    if not symbols:
        print("No AI-reviewed picks yet. Set ANALYSIS_MODE=shadow and wait for the next daily scan.")
        return
    prices = YahooEodProvider().fetch_many(symbols, period="2y", auto_adjust=False)
    for verdict, result in by_verdict(runs, prices, datetime.now(IST)).items():
        print(f"{verdict:8s} closed={result['closed']} win_rate={result['win_rate_pct']}% "
              f"average_return={result['average_return_pct']}% open={result['open']} "
              f"not_bought={result['not_bought']}")


if __name__ == "__main__":
    main()
