"""NSE trading days, used to decide which first buy days a simulation may start on.

The exchange can change holidays at short notice; update this list from NSE circulars.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
ORDER_CUTOFF = time(9, 0)    # after this, today's opening price can no longer be had
DATA_SETTLED = time(16, 0)   # today's daily bar is used from here
CALENDAR_END = date(2027, 12, 31)
MAX_DAYS_AHEAD = 60

HOLIDAYS = {
    date(2026, 12, 25): "Christmas",
    date(2027, 1, 26): "Republic Day",
    date(2027, 3, 10): "Id-Ul-Fitr",
    date(2027, 3, 22): "Holi",
    date(2027, 3, 26): "Good Friday",
    date(2027, 4, 14): "Ambedkar Jayanti",
    date(2027, 4, 15): "Ram Navami",
    date(2027, 4, 19): "Mahavir Jayanti",
    date(2027, 5, 17): "Bakri Id",
    date(2027, 6, 16): "Muharram",
    date(2027, 10, 29): "Diwali",
}


def is_trading_day(day):
    return day.weekday() < 5 and day not in HOLIDAYS


def next_trading_day(day):
    day += timedelta(days=1)
    while not is_trading_day(day):
        day += timedelta(days=1)
    return day


def previous_trading_day(day):
    day -= timedelta(days=1)
    while not is_trading_day(day):
        day -= timedelta(days=1)
    return day


def buy_day_range(now=None):
    """(earliest, latest) first buy day. The earliest is the next open that has not happened yet."""
    now = now or datetime.now(IST)
    today = now.date()
    earliest = today if is_trading_day(today) and now.time() < ORDER_CUTOFF else next_trading_day(today)
    return earliest, min(today + timedelta(days=MAX_DAYS_AHEAD), CALENDAR_END)


def check_buy_day(value, now=None):
    """Raise ValueError with a readable reason if a new simulation may not start on this day."""
    day = date.fromisoformat(value)
    earliest, latest = buy_day_range(now)
    if not is_trading_day(day):
        raise ValueError(f"{day:%d %b} is not a trading day")
    if day < earliest:
        raise ValueError(f"The {day:%d %b} opening has already passed; the earliest first buy day is {earliest:%d %b}")
    if day > latest:
        raise ValueError(f"Choose a first buy day up to {latest:%d %b %Y}")
