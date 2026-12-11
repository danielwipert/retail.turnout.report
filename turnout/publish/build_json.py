"""Build data/quarters/{YYYY-Qn}.json (spec 8.1) from the per-chain history files.

Fields that later phases fill are present but empty:
  sector_context_yoy (open item O-3).
fiscal_period and health come from SEC XBRL (Phase 4); null until data/xbrl/ has the chain.
"""

from __future__ import annotations

from turnout.compute.cpi import group_cpi
from turnout.compute.peers import group_medians

SPEC_VERSION = "2.1"

# Name used in the "macro.cpi_yoy" block -> group whose deflator it is
CPI_NAMES = {
    "food_away_from_home": "full_service",
    "mass_club_value": "mass_club_value",
    "core_goods": "home_specialty",
}


HEALTH_FIELDS = ["revenue_growth_pct", "op_margin_yoy_bps", "fcf_margin_ttm_pct",
                 "inventory_sales_spread_pct", "interest_coverage_ttm", "grade", "triggers",
                 "xbrl_tags_used", "accession", "flags", "not_computed"]


def _health(block: dict | None) -> dict | None:
    """Spec 8.1 health block. Full inputs (values, tags, accessions) stay in data/history."""
    return {k: block.get(k) for k in HEALTH_FIELDS} if block else None


def _core_entry(h: dict, q: dict) -> dict:
    derived = dict(q["derived"])
    return {
        "ticker": h["ticker"],
        "company_name": h["company_name"],
        "cik": h["cik"],
        "group": h["group"],
        "segment": h["segment"],
        "fiscal_period": q.get("fiscal_period"),
        "period_end_date": q["period_end_date"],
        "metrics": q["metrics"],
        "derived": {
            "net_unit_growth_pct": derived.get("net_unit_growth_pct"),
            "margin_yoy_bps": derived.get("margin_yoy_bps"),
            "price_masking_spread": derived.get("price_masking_spread"),
            "real_ticket_growth_pct": derived.get("real_ticket_growth_pct"),
            "peer_share_delta_pct": derived.get("peer_share_delta_pct"),
            "badge": derived.get("badge"),
            "tags": derived.get("tags", []),
        },
        "not_computed": q["not_computed"],
        "notes": q["notes"],
        "flags": q["flags"],
        "excluded_inputs": q["excluded_inputs"],
        "cpi": q.get("cpi"),
        "peers": q.get("peers"),
        "health": _health(q.get("health")),
        "provenance": q["provenance"],
    }


def _watch_entry(h: dict, q: dict) -> dict:
    """Spec 8.1 watch_list row: comp + direction arrows + health grade, with the quotes."""
    m, prov = q["metrics"], q["provenance"]
    return {
        "ticker": h["ticker"],
        "company_name": h["company_name"],
        "group": h["group"],
        "fiscal_period": q.get("fiscal_period"),
        "period_end_date": q["period_end_date"],
        "comp_sales_pct": m.get("comp_sales_pct"),
        "traffic_direction": m.get("traffic_direction"),
        "ticket_direction": m.get("ticket_direction"),
        "health": _health(q.get("health")),
        "quotes": {k: v.get("quote") for k, v in prov.items()},
        "excluded_inputs": q["excluded_inputs"],
    }


def build_quarter(histories: list[dict], calendar_quarter: str, cpi: dict | None) -> dict:
    core, not_yet, watch = [], [], []
    for h in sorted(histories, key=lambda h: (h["group"], h["ticker"])):
        if h.get("tier") != "core":
            match = [q for q in h["quarters"] if q["calendar_quarter"] == calendar_quarter]
            if match:
                watch.append(_watch_entry(h, match[0]))
            continue
        match = [q for q in h["quarters"] if q["calendar_quarter"] == calendar_quarter]
        if match:
            core.append(_core_entry(h, match[0]))
        elif h["quarters"]:
            not_yet.append({"ticker": h["ticker"],
                            "latest_calendar_quarter": h["quarters"][-1]["calendar_quarter"]})

    cpi_yoy = {}
    for name, group in CPI_NAMES.items():
        d = group_cpi(cpi, group, calendar_quarter) if cpi else None
        cpi_yoy[name] = d["cpi_yoy_pct"] if d else None

    return {
        "calendar_quarter": calendar_quarter,
        "spec_version": SPEC_VERSION,
        "macro": {"cpi_yoy": cpi_yoy, "sector_context_yoy": {}},
        "peer_medians": group_medians(histories, calendar_quarter),
        "core": core,
        "not_yet_reported": not_yet,
        "watch_list": watch,
    }
