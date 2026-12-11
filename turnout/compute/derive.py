"""Derived signals (spec 4.2) for one chain, quarter by quarter.

Built so far:
  net_unit_growth_pct   (units_t - units_t-4) / units_t-4 x 100
  margin_yoy_bps        (margin_t - margin_t-4) x 100
  price_masking_spread  comp_ticket_pct - comp_traffic_pct

  real_ticket_growth_pct comp_ticket_pct - group CPI YoY for the calendar quarter

Still to come in Phase 3: peer_share_delta_pct (needs peers) and badges.

Rules (design principles):
- Only values with status verified / derived / approved_manual are used.
  Flagged, rejected and missing values count as "no number".
- A missing input means the signal is null, with the reason written down. Never a guess.
"""

from __future__ import annotations

from datetime import date

from turnout.compute.calendar import align, year_ago
from turnout.compute.cpi import group_cpi
from turnout.universe import Chain

USABLE = {"verified", "derived", "approved_manual"}
INPUTS = ["comp_sales_pct", "comp_traffic_pct", "comp_ticket_pct", "ending_units", "margin_pct"]
RESTAURANT_GROUPS = {"limited_service", "full_service"}

# The year-ago quarter should end about a year earlier (364 days for 52-week
# calendars, 371 after a 53-week year, 365/366 for month-end calendars).
YEAR_AGO_MIN_DAYS = 350
YEAR_AGO_MAX_DAYS = 380


def margin_type(chain: Chain) -> str:
    return "restaurant_level" if chain.group in RESTAURANT_GROUPS else "gross"


def usable_value(field: dict | None):
    if not field or field.get("status") not in USABLE:
        return None
    return field.get("value")


def _metrics(result: dict, chain: Chain) -> tuple[dict, dict, dict]:
    """Return (metrics, provenance, excluded) for one extracted quarter."""
    fields = result.get("fields", {})
    metrics: dict = {}
    provenance: dict = {}
    excluded: dict = {}
    for name in INPUTS:
        f = fields.get(name) or {}
        metrics[name] = usable_value(f)
        status = f.get("status", "missing")
        if f.get("value") is not None and status not in USABLE:
            excluded[name] = {"value": f.get("value"), "status": status,
                              "review_issue": f.get("review_issue")}
        if metrics[name] is not None:
            source = f.get("source")
            provenance[name] = {
                "value": f["value"],
                "quote": f.get("quote"),
                "source": source,
                "accession": (result.get("earnings_8k_accession") if source == "press_release"
                              else result.get("periodic_accession")),
                "status": status,
            }
    ticket = fields.get("comp_ticket_pct") or {}
    metrics["ticket_is_derived"] = metrics["comp_ticket_pct"] is not None and ticket.get("status") == "derived"
    margin = fields.get("margin_pct") or {}
    metrics["margin_basis"] = margin.get("basis") if metrics["margin_pct"] is not None else None
    metrics["margin_type"] = margin_type(chain)
    return metrics, provenance, excluded


def _yoy(now: dict, then: dict | None) -> tuple[dict, dict, list[str]]:
    """Year-over-year signals. Returns (values, reasons-for-null, notes)."""
    values = {"net_unit_growth_pct": None, "margin_yoy_bps": None}
    reasons: dict[str, str] = {}
    notes: list[str] = []
    if then is None:
        return values, {k: "no year-ago quarter" for k in values}, notes

    u_now, u_then = now["ending_units"], then["ending_units"]
    if u_now is None or u_then is None:
        reasons["net_unit_growth_pct"] = "store count missing " + ("this quarter" if u_now is None else "a year ago")
    elif u_then <= 0:
        reasons["net_unit_growth_pct"] = "year-ago store count is zero"
    else:
        values["net_unit_growth_pct"] = round((u_now - u_then) / u_then * 100, 1)

    m_now, m_then = now["margin_pct"], then["margin_pct"]
    if m_now is None or m_then is None:
        reasons["margin_yoy_bps"] = "margin missing " + ("this quarter" if m_now is None else "a year ago")
    else:
        values["margin_yoy_bps"] = round((m_now - m_then) * 100)
        b_now, b_then = now["margin_basis"], then["margin_basis"]
        if b_now and b_then and b_now != b_then:
            notes.append(f"margin basis differs: {b_now} now vs {b_then} a year ago")
    return values, reasons, notes


WATCH_INPUTS = ["comp_sales_pct", "traffic_direction", "ticket_direction"]
DIRECTIONS = {"up", "down", "flat"}


def _watch_metrics(result: dict) -> tuple[dict, dict, dict]:
    fields = result.get("fields", {})
    metrics, provenance, excluded = {}, {}, {}
    for name in WATCH_INPUTS:
        f = fields.get(name) or {}
        value = usable_value(f)
        if name != "comp_sales_pct" and value not in DIRECTIONS:
            value = None
        metrics[name] = value
        status = f.get("status", "missing")
        if f.get("value") is not None and status not in USABLE:
            excluded[name] = {"value": f.get("value"), "status": status, "review_issue": f.get("review_issue")}
        if value is not None:
            source = f.get("source")
            provenance[name] = {
                "value": f["value"], "quote": f.get("quote"), "source": source,
                "accession": (result.get("earnings_8k_accession") if source == "press_release"
                              else result.get("periodic_accession")),
                "status": status,
            }
    return metrics, provenance, excluded


def build_watch_history(chain: Chain, results: list[dict]) -> dict:
    """Watch-list chain (spec 3.2): comp % plus direction arrows. No vitals signals or badge;
    Company Health is added later like any chain."""
    results = [r for r in results if "fields" in r and r.get("period_end")]
    by_end = {date.fromisoformat(r["period_end"]): r for r in results}
    cal = align(list(by_end))
    quarters = []
    for end in sorted(by_end):
        info = cal[end]
        metrics, provenance, excluded = _watch_metrics(by_end[end])
        quarters.append({
            "calendar_quarter": info["calendar_quarter"],
            "period_end_date": end.isoformat(),
            "period_start_date": info["period_start"],
            "start_basis": info["start_basis"],
            "days": info["days"],
            "metrics": metrics,
            "derived": {},
            "not_computed": {},
            "notes": [],
            "flags": ["start_date_assumed"] if info["start_basis"] == "assumed_13_weeks" else [],
            "excluded_inputs": excluded,
            "provenance": provenance,
        })
    return {
        "ticker": chain.ticker, "company_name": chain.name, "cik": chain.cik,
        "group": chain.group, "segment": chain.segment, "tier": chain.tier, "quarters": quarters,
    }


def build_history(chain: Chain, results: list[dict], cpi: dict | None = None) -> dict:
    """All quarters for one chain, oldest first, with calendar labels and derived signals.

    `cpi` is {series_id: {"YYYY-MM": index level}} from data/macro/cpi.json (None = not loaded).
    Watch-list chains get build_watch_history instead.
    """
    if chain.tier != "core":
        return build_watch_history(chain, results)
    results = [r for r in results if "fields" in r and r.get("period_end")]
    by_end = {date.fromisoformat(r["period_end"]): r for r in results}
    cal = align(list(by_end))

    labels: dict[str, list[date]] = {}
    for end, info in cal.items():
        labels.setdefault(info["calendar_quarter"], []).append(end)

    quarters: list[dict] = []
    metrics_by_label: dict[str, dict] = {}
    staged = []
    for end in sorted(by_end):
        metrics, provenance, excluded = _metrics(by_end[end], chain)
        staged.append((end, metrics, provenance, excluded))
        label = cal[end]["calendar_quarter"]
        if len(labels[label]) == 1:
            metrics_by_label[label] = {"period_end": end, **metrics}

    for end, metrics, provenance, excluded in staged:
        info = cal[end]
        label = info["calendar_quarter"]
        flags: list[str] = []
        if info["start_basis"] == "assumed_13_weeks":
            flags.append("start_date_assumed")

        then = None
        then_reason = None
        if len(labels[label]) > 1:
            flags.append("calendar_collision")
            then_reason = "two fiscal quarters map to the same calendar quarter"
        else:
            then = metrics_by_label.get(year_ago(label))
            if then is not None:
                gap = (end - then["period_end"]).days
                if not YEAR_AGO_MIN_DAYS <= gap <= YEAR_AGO_MAX_DAYS:
                    then, then_reason = None, f"year-ago quarter ended {gap} days earlier (expected ~365)"

        yoy, reasons, notes = _yoy(metrics, then)
        if then_reason:
            reasons = {k: then_reason for k in yoy}

        traffic, ticket = metrics["comp_traffic_pct"], metrics["comp_ticket_pct"]
        if traffic is None or ticket is None:
            spread = None
            reasons["price_masking_spread"] = "traffic missing" if traffic is None else "ticket missing"
        else:
            spread = round(ticket - traffic, 1)

        deflator = group_cpi(cpi, chain.group, label) if cpi else None
        if ticket is None:
            real_ticket = None
            reasons["real_ticket_growth_pct"] = "ticket missing"
        elif deflator is None:
            real_ticket = None
            reasons["real_ticket_growth_pct"] = (f"CPI not available for {label}" if cpi
                                                 else "CPI not loaded (run fetch-cpi)")
        else:
            real_ticket = round(ticket - deflator["cpi_yoy_pct"], 1)

        quarters.append({
            "calendar_quarter": label,
            "period_end_date": end.isoformat(),
            "period_start_date": info["period_start"],
            "start_basis": info["start_basis"],
            "days": info["days"],
            "year_ago_period_end": then["period_end"].isoformat() if then else None,
            "metrics": metrics,
            "derived": {**yoy, "price_masking_spread": spread, "real_ticket_growth_pct": real_ticket},
            "cpi": deflator,
            "not_computed": dict(sorted(reasons.items())),
            "notes": notes,
            "flags": flags,
            "excluded_inputs": excluded,
            "provenance": provenance,
        })

    return {
        "ticker": chain.ticker,
        "company_name": chain.name,
        "cik": chain.cik,
        "group": chain.group,
        "segment": chain.segment,
        "tier": chain.tier,
        "quarters": quarters,
    }
