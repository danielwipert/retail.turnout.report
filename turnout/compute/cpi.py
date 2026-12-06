"""CPI deflators per group (spec 6.1, decision O-1).

- Not-seasonally-adjusted CPI-U series.
- Monthly YoY % = (index this month / index same month last year - 1) x 100.
- Quarterly YoY = average of the 3 monthly YoY values in the calendar quarter.
  If any of the 3 months is missing, the quarter is null (never a partial average).
- Mass, Club & Value = 50/50 average of Food at Home and Commodities less food & energy
  (decision O-1 = A, 2026-12-06).

Raw monthly index levels are saved to data/macro/cpi.json so every deflator can be
recomputed and checked by hand against FRED.
"""

from __future__ import annotations

FOOD_AWAY = "CUUR0000SEFV"   # Food away from home
FOOD_HOME = "CUUR0000SAF11"  # Food at home
CORE_GOODS = "CUUR0000SACL1E"  # Commodities less food and energy commodities

SERIES = {
    FOOD_AWAY: "CPI-U: Food away from home (NSA)",
    FOOD_HOME: "CPI-U: Food at home (NSA)",
    CORE_GOODS: "CPI-U: Commodities less food and energy commodities (NSA)",
}

# group -> list of (series, weight)
GROUP_DEFLATORS: dict[str, list[tuple[str, float]]] = {
    "limited_service": [(FOOD_AWAY, 1.0)],
    "full_service": [(FOOD_AWAY, 1.0)],
    "mass_club_value": [(FOOD_HOME, 0.5), (CORE_GOODS, 0.5)],
    "home_specialty": [(CORE_GOODS, 1.0)],
}


def _months_of(calendar_quarter: str) -> list[str]:
    year, q = calendar_quarter.split("-Q")
    first = (int(q) - 1) * 3 + 1
    return [f"{year}-{m:02d}" for m in range(first, first + 3)]


def _year_before(month: str) -> str:
    year, m = month.split("-")
    return f"{int(year) - 1}-{m}"


def monthly_yoy(levels: dict[str, float], month: str) -> float | None:
    now, then = levels.get(month), levels.get(_year_before(month))
    if now is None or then is None or then == 0:
        return None
    return (now / then - 1) * 100


def quarterly_yoy(levels: dict[str, float], calendar_quarter: str) -> float | None:
    values = [monthly_yoy(levels, m) for m in _months_of(calendar_quarter)]
    if any(v is None for v in values):
        return None
    return sum(values) / 3


def group_cpi(cpi: dict[str, dict[str, float]], group: str, calendar_quarter: str) -> dict | None:
    """Deflator for a group and calendar quarter, with the parts it was built from.

    `cpi` is {series_id: {"YYYY-MM": index level}}. Returns None if any part is missing.
    """
    parts = []
    for series, weight in GROUP_DEFLATORS.get(group, []):
        yoy = quarterly_yoy(cpi.get(series, {}), calendar_quarter)
        if yoy is None:
            return None
        parts.append({"series": series, "weight": weight, "quarterly_yoy_pct": round(yoy, 2)})
    if not parts:
        return None
    value = sum(p["weight"] * p["quarterly_yoy_pct"] for p in parts)
    return {"cpi_yoy_pct": round(value, 2), "calendar_quarter": calendar_quarter, "parts": parts}
