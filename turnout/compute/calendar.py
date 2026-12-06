"""Calendar alignment (spec 6.3).

Each fiscal quarter is assigned to the calendar quarter that holds most of its days.
Companies only tell us the period END date, so the start date is worked out:

- If we have the chain's previous quarter and it ended 80-120 days earlier, the
  quarter starts the day after it ended (exact; handles 12-, 13-, 14- and 16-week quarters).
- Otherwise we assume a standard 13-week quarter (91 days, end date included).
  The quarter is marked `start_basis: "assumed_13_weeks"` so this is visible.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

MIN_QUARTER_DAYS = 80
MAX_QUARTER_DAYS = 120
ASSUMED_DAYS = 91


def calendar_quarter_of(day: date) -> str:
    return f"{day.year}-Q{(day.month - 1) // 3 + 1}"


def majority_quarter(start: date, end: date) -> str:
    """Calendar quarter containing most days of start..end (both included).

    A tie (possible only for an even number of days split exactly in half) goes to
    the later quarter, the one that contains the period end date.
    """
    if end < start:
        raise ValueError(f"period ends ({end}) before it starts ({start})")
    days = Counter(calendar_quarter_of(start + timedelta(n)) for n in range((end - start).days + 1))
    best = max(days.values())
    return max(q for q, n in days.items() if n == best)  # "2026-Q3" sorts correctly as text


def period_start(end: date, previous_end: date | None) -> tuple[date, str]:
    """Return (start date, how we know it)."""
    if previous_end is not None:
        gap = (end - previous_end).days
        if MIN_QUARTER_DAYS <= gap <= MAX_QUARTER_DAYS:
            return previous_end + timedelta(days=1), "previous_period_end"
    return end - timedelta(days=ASSUMED_DAYS - 1), "assumed_13_weeks"


def align(period_ends: list[date]) -> dict[date, dict]:
    """Calendar info for each period end of ONE chain.

    Returns {period_end: {"calendar_quarter", "period_start", "start_basis", "days"}}.
    """
    out: dict[date, dict] = {}
    previous: date | None = None
    for end in sorted(period_ends):
        start, basis = period_start(end, previous)
        out[end] = {
            "calendar_quarter": majority_quarter(start, end),
            "period_start": start.isoformat(),
            "start_basis": basis,
            "days": (end - start).days + 1,
        }
        previous = end
    return out


def year_ago(calendar_quarter: str) -> str:
    year, q = calendar_quarter.split("-")
    return f"{int(year) - 1}-{q}"
