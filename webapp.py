import os
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

import db

app = FastAPI()
templates = Jinja2Templates(directory=os.path.join(os.path.dirname(__file__), "templates"))

TREND_DAYS = 10


def get_db_path() -> str:
    """Return the SQLite database path to use for this request.

    Read fresh from the DB_PATH environment variable on every call (rather
    than caching it at import time) so tests can monkeypatch a per-test
    temp DB path and have it take effect immediately.

    Returns:
        The configured DB_PATH, or "/data/gcube.db" if unset.
    """
    return os.environ.get("DB_PATH", "/data/gcube.db")


def _shift_date(date_str: str, delta_days: int) -> str:
    """Shift a "YYYY-MM-DD" date string by a number of days.

    Args:
        date_str: Date to shift, as "YYYY-MM-DD".
        delta_days: Number of days to add (negative to go backward).

    Returns:
        The shifted date, as "YYYY-MM-DD".
    """
    shifted = datetime.strptime(date_str, "%Y-%m-%d") + timedelta(days=delta_days)
    return shifted.strftime("%Y-%m-%d")


@app.get("/", response_class=HTMLResponse)
def index(request: Request, date: str | None = None, trend_end: str | None = None) -> HTMLResponse:
    """Render the verification dashboard for a given date.

    Args:
        request: The incoming request (required by Jinja2Templates).
        date: Date to display, as "YYYY-MM-DD". Defaults to today's date
            in Asia/Seoul (KST) when omitted.
        trend_end: Last date (inclusive) of the 10-day invalid-count trend
            window, as "YYYY-MM-DD". Independent of `date` — lets the trend
            chart be paged backward/forward a day at a time without
            changing which date's detail table is shown below it. Defaults
            to today, and is clamped to never exceed today (no future data).

    Returns:
        The rendered index.html template, showing the checks recorded for
        `date`, plus a trend chart covering the 10 days ending at
        `trend_end`.
    """
    conn = db.init_db(get_db_path())
    try:
        if date is None:
            date = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
        checks = _sort_checks_for_display(db.get_checks(conn, check_date=date))
        all_checks = db.get_checks(conn)
    finally:
        conn.close()

    today = datetime.now(ZoneInfo("Asia/Seoul")).strftime("%Y-%m-%d")
    if trend_end is None or trend_end > today:
        trend_end = today

    trend_checks = [row for row in all_checks if row["check_date"] <= trend_end]
    trend = _recent_invalid_trend(trend_checks, days=TREND_DAYS)
    trend_points = _trend_chart_points(trend)
    trend_ticks = _trend_axis_ticks(trend)

    return templates.TemplateResponse(
        request,
        "index.html",
        {
            "checks": checks,
            "selected_date": date,
            "active_page": "dashboard",
            "trend": trend,
            "trend_points": trend_points,
            "trend_ticks": trend_ticks,
            "trend_end": trend_end,
            "trend_prev": _shift_date(trend_end, -1),
            "trend_next": _shift_date(trend_end, 1),
            "trend_next_disabled": trend_end >= today,
        },
    )


def _gpu_sort_number(gpu: str) -> int:
    """Extract the numeric model number from a GPU name for numeric sorting.

    Plain alphabetical sort would put "RTX 5090" before "RTX 3070" (since
    "5" < "R" is false but string comparison of "RTX 3070" vs "RTX 5090"
    coincidentally works only because both share the "RTX " prefix); this
    extracts the digits so GPU families with different prefixes still sort
    by model number.

    Args:
        gpu: GPU model name, e.g. "RTX 5090".

    Returns:
        The first integer found in gpu, or 0 if it has no digits.
    """
    match = re.search(r"\d+", gpu)
    return int(match.group()) if match else 0


def _sort_checks_for_display(checks: list[dict]) -> list[dict]:
    """Sort check rows for display in the dashboard's detail table.

    Order: tier ascending (tier2 before tier3), then GPU model grouped
    together with the lowest GPU number first, then node_name for a
    stable, readable order within a GPU group.

    Args:
        checks: Rows as returned by db.get_checks.

    Returns:
        A new, sorted list; the input list is left unmodified.
    """
    return sorted(
        checks,
        key=lambda row: (row["tier"], _gpu_sort_number(row["gpu"]), row["gpu"], row["node_name"] or ""),
    )


def _aggregate_counts(checks: list[dict], group_key) -> dict[str, dict[str, int]]:
    """Group check rows by group_key(row) and tally valid/invalid/unknown counts.

    Args:
        checks: Rows as returned by db.get_checks.
        group_key: Callable that extracts the grouping key (e.g. the full
            check_date, or a "YYYY-MM" month prefix of it) from one row.

    Returns:
        Dict mapping each distinct group key to
        {"total", "valid" (is_valid == 1), "invalid" (is_valid == 0),
        "unknown" (is_valid is None)}.
    """
    grouped: dict[str, dict[str, int]] = {}
    for row in checks:
        bucket = group_key(row)
        entry = grouped.setdefault(bucket, {"total": 0, "valid": 0, "invalid": 0, "unknown": 0})
        entry["total"] += 1
        if row["is_valid"] == 1:
            entry["valid"] += 1
        elif row["is_valid"] == 0:
            entry["invalid"] += 1
        else:
            entry["unknown"] += 1
    return grouped


def _summarize_by_date(checks: list[dict]) -> list[dict]:
    """Aggregate check rows into one summary row per check_date.

    Args:
        checks: Rows as returned by db.get_checks (any date range; rows
            outside the range of interest should already be filtered out
            by the caller before calling this).

    Returns:
        One dict per distinct check_date present in checks, with keys
        "date", "total", "valid", "invalid", and "unknown" (see
        _aggregate_counts), sorted by date descending (most recent first).
    """
    grouped = _aggregate_counts(checks, lambda row: row["check_date"])
    return [{"date": check_date, **counts} for check_date, counts in sorted(grouped.items(), reverse=True)]


def _summarize_by_month(checks: list[dict]) -> list[dict]:
    """Aggregate check rows into one summary row per calendar month.

    Args:
        checks: Rows as returned by db.get_checks (any date range).

    Returns:
        One dict per distinct "YYYY-MM" month present in checks, with keys
        "month", "total", "valid", "invalid", and "unknown" (see
        _aggregate_counts), sorted by month descending (most recent first).
    """
    grouped = _aggregate_counts(checks, lambda row: row["check_date"][:7])
    return [{"month": month, **counts} for month, counts in sorted(grouped.items(), reverse=True)]


def _recent_invalid_trend(checks: list[dict], days: int = TREND_DAYS) -> list[dict]:
    """Compute the daily 부적합(invalid) count trend for the most recent dates with data.

    Args:
        checks: Rows as returned by db.get_checks (any date range).
        days: Maximum number of most-recent distinct dates to include.

    Returns:
        List of {"date", "invalid"} dicts, one per date, oldest first
        (chronological order, suitable for a left-to-right trend chart).
        "invalid" is the raw count of that day's checks with is_valid == 0.
    """
    daily_summary = _summarize_by_date(checks)  # already sorted descending by date
    recent = daily_summary[:days]
    recent.reverse()
    return [{"date": entry["date"], "invalid": entry["invalid"]} for entry in recent]


def _trend_chart_points(trend: list[dict], padding_pct: float = 8.0) -> list[dict]:
    """Convert an invalid-count trend into 0-100 percentage coordinates for a chart.

    Both x_pct and y_pct are percentages (0-100) of the chart's width and
    height. Using percentages (rather than fixed pixel values) lets the
    same coordinate pair drive both the SVG polyline (viewBox="0 0 100
    100") and an absolutely-positioned HTML overlay for the dot markers —
    the HTML overlay is necessary because the SVG viewBox is stretched
    independently on each axis to fill a wide, short chart area, which
    would otherwise distort circular dot markers drawn directly in SVG.

    The y-axis is scaled so 0 sits at the bottom and the highest count in
    the trend sits near the top; if every day has zero invalid checks, all
    points sit at the bottom.

    Args:
        trend: Output of _recent_invalid_trend.
        padding_pct: Vertical padding (percentage points) reserved at the
            top and bottom so the topmost/bottommost points aren't drawn
            flush against the chart's edge.

    Returns:
        List of {"x_pct", "y_pct", "date", "invalid"} dicts, in the same
        order as trend (chronological, oldest first). Empty list if trend
        is empty.
    """
    if not trend:
        return []
    usable = 100 - 2 * padding_pct
    n = len(trend)
    max_count = max((entry["invalid"] for entry in trend), default=0) or 1
    points = []
    for i, entry in enumerate(trend):
        x_pct = (i / (n - 1) * 100) if n > 1 else 50.0
        y_pct = padding_pct + usable * (1 - entry["invalid"] / max_count)
        points.append(
            {"x_pct": round(x_pct, 2), "y_pct": round(y_pct, 2), "date": entry["date"], "invalid": entry["invalid"]}
        )
    return points


def _trend_axis_ticks(trend: list[dict], padding_pct: float = 8.0, tick_count: int = 3) -> list[dict]:
    """Compute rough y-axis tick labels (count + position) for the invalid-count chart.

    Ticks are evenly spaced from the highest count (top) down to 0
    (bottom) — a rough scale, not necessarily "nice round numbers", which
    is adequate given the small counts this chart deals with.

    Args:
        trend: Output of _recent_invalid_trend (only its max count is used).
        padding_pct: Must match the padding_pct used for _trend_chart_points
            so tick positions line up with the plotted points.
        tick_count: Number of tick marks to generate.

    Returns:
        List of {"value", "y_pct"} dicts, top to bottom (highest value
        first). A single {"value": 0, ...} tick if there's no data or the
        highest count is 0.
    """
    max_count = max((entry["invalid"] for entry in trend), default=0)
    if max_count == 0:
        return [{"value": 0, "y_pct": 100 - padding_pct}]
    usable = 100 - 2 * padding_pct
    ticks = []
    for i in range(tick_count):
        fraction = i / (tick_count - 1) if tick_count > 1 else 0.0
        value = round(max_count * (1 - fraction))
        y_pct = padding_pct + usable * fraction
        ticks.append({"value": value, "y_pct": round(y_pct, 2)})
    return ticks


def _current_month_range() -> tuple[str, str]:
    """Return the first and last day of the current KST month.

    Returns:
        (first_day, last_day) as "YYYY-MM-DD" strings.
    """
    today = datetime.now(ZoneInfo("Asia/Seoul")).date()
    first = today.replace(day=1)
    next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    last = next_month - timedelta(days=1)
    return first.strftime("%Y-%m-%d"), last.strftime("%Y-%m-%d")


def _current_year_range() -> tuple[str, str]:
    """Return January 1 and December 31 of the current KST year.

    Returns:
        (first_day, last_day) as "YYYY-MM-DD" strings.
    """
    year = datetime.now(ZoneInfo("Asia/Seoul")).year
    return f"{year}-01-01", f"{year}-12-31"


@app.get("/daily", response_class=HTMLResponse)
def daily(request: Request, start_date: str | None = None, end_date: str | None = None) -> HTMLResponse:
    """Render a daily summary within a date range: one row per date with verified/valid/invalid/unknown counts.

    Args:
        request: The incoming request (required by Jinja2Templates).
        start_date: First date (inclusive) of the range, as "YYYY-MM-DD".
        end_date: Last date (inclusive) of the range, as "YYYY-MM-DD".
            When either bound is omitted, both default to the first and
            last day of the current month in Asia/Seoul (KST).

    Returns:
        The rendered daily.html template, showing one summary row per
        date within [start_date, end_date] that has at least one recorded check.
    """
    conn = db.init_db(get_db_path())
    try:
        if start_date is None or end_date is None:
            default_start, default_end = _current_month_range()
            start_date = start_date or default_start
            end_date = end_date or default_end
        all_checks = db.get_checks(conn)
    finally:
        conn.close()

    ranged_checks = [row for row in all_checks if start_date <= row["check_date"] <= end_date]
    summary_rows = _summarize_by_date(ranged_checks)

    return templates.TemplateResponse(
        request,
        "daily.html",
        {"summary_rows": summary_rows, "start_date": start_date, "end_date": end_date, "active_page": "daily"},
    )


@app.get("/monthly", response_class=HTMLResponse)
def monthly(request: Request, start_date: str | None = None, end_date: str | None = None) -> HTMLResponse:
    """Render a monthly summary within a date range: one row per calendar month.

    Args:
        request: The incoming request (required by Jinja2Templates).
        start_date: First date (inclusive) of the range, as "YYYY-MM-DD".
        end_date: Last date (inclusive) of the range, as "YYYY-MM-DD".
            When either bound is omitted, both default to January 1 and
            December 31 of the current year in Asia/Seoul (KST).

    Returns:
        The rendered monthly.html template, showing one summary row per
        month within [start_date, end_date] that has at least one recorded check.
    """
    conn = db.init_db(get_db_path())
    try:
        if start_date is None or end_date is None:
            default_start, default_end = _current_year_range()
            start_date = start_date or default_start
            end_date = end_date or default_end
        all_checks = db.get_checks(conn)
    finally:
        conn.close()

    ranged_checks = [row for row in all_checks if start_date <= row["check_date"] <= end_date]
    summary_rows = _summarize_by_month(ranged_checks)

    return templates.TemplateResponse(
        request,
        "monthly.html",
        {"summary_rows": summary_rows, "start_date": start_date, "end_date": end_date, "active_page": "monthly"},
    )


@app.get("/healthz")
def healthz() -> dict[str, str]:
    """Liveness/readiness probe endpoint.

    Returns:
        {"status": "ok"} with a 200 status code.
    """
    return {"status": "ok"}
