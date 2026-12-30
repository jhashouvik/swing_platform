"""Weekly retraining: rebuild history, learn from it, and store the result. python -m app.learning.retrain"""
from ..backtest import run_backtest

if __name__ == "__main__":
    report = run_backtest(lambda *a: None)
    learning = report.get("learning", {})
    print(report["created_at"], "model active:", learning.get("active"), "-", learning.get("reason"))
