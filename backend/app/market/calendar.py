"""NSE trading days, used to decide which first buy days a simulation may start on.

The exchange can change holidays at short notice; update this list from NSE circulars.
"""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
ORDER_CUTOFF = time(9, 0)  # after this, today's opening price can no longer be had
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)
REFRESH_WINDOWS = ((time(9, 0), time(9, 30)), (time(15, 15), time(15, 45)))
TRACKER_HOURS = (time(9, 0), time(15, 45))  # 15 minutes either side of the session
NEWS_HOURS = (time(8, 0), time(16, 0))  # global cues and market headlines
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


def holiday_notice(today):
    """A line about an exchange holiday, from the last trading day before it until the holiday ends."""
    day = today
    while True:
        if day in HOLIDAYS and day.weekday() < 5:
            when = "today" if day == today else "tomorrow" if day - today == timedelta(days=1) else f"on {day:%A}"
            return f"Market closed {when}, {day.day} {day:%b}: {HOLIDAYS[day]}."
        day += timedelta(days=1)
        if day.weekday() < 5 and day not in HOLIDAYS:
            return None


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



def is_market_refresh_window(now=None):
    """Only allow scheduled/live market-data refreshes around the NSE open and close.

    Windows are 09:00–09:30 and 15:15–15:45 IST on exchange trading days.
    Historical backtests and learning jobs do not use this gate.
    """
    now = now or datetime.now(IST)
    if now.tzinfo is None:
        now = now.replace(tzinfo=IST)
    local = now.astimezone(IST)
    return is_trading_day(local.date()) and any(
        start <= local.time() <= end for start, end in REFRESH_WINDOWS
    )


def is_tracker_hours(now=None):
    """The tracker follows open trades all through the session, unlike the other live panels."""
    return _within(TRACKER_HOURS, now or datetime.now(IST))


def is_news_hours(now=None):
    return _within(NEWS_HOURS, now or datetime.now(IST))


def _within(hours, now):
    local = now.replace(tzinfo=IST) if now.tzinfo is None else now.astimezone(IST)
    # Whole minutes: a job started at the closing minute runs a moment after it and must still count.
    minute = local.time().replace(second=0, microsecond=0)
    return is_trading_day(local.date()) and hours[0] <= minute <= hours[1]


def next_market_refresh_interval_ms(now=None):
    """Client polling hint: one minute in refresh windows, fifteen minutes otherwise."""
    return 60_000 if is_market_refresh_window(now) else 900_000
