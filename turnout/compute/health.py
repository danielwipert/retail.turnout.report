"""Company Health layer (spec 7A). Pure arithmetic on saved XBRL facts; no LLM, no network.

Quarter math (7A.2), done the same way for every flow item:
  - "direct":         a fact covering exactly this quarter (prev quarter end + 1 .. this end)
  - "ytd_difference": two facts with the same start date, ending this quarter and last
                      quarter. This gives Q4 = full year - first nine months for the income
                      statement, and this YTD - last YTD for cash flow.
Balances (inventory, debt) are the value at quarter end.

When the same period appears in several filings (later filings repeat it as a
comparative, sometimes restated), the most recently filed value is used.
Every value records its tag, method and source accession(s).
"""

from __future__ import annotations

from datetime import date, timedelta

from turnout.sources.xbrl import tags_for

FLOW = ["revenue", "operating_income", "operating_cash_flow", "capex", "interest_expense"]
BALANCE = ["inventory", "debt"]
RESTAURANT_GROUPS = {"limited_service", "full_service"}

QUARTER_DAYS = (80, 120)     # one fiscal quarter (12-16 weeks)
YEAR_DAYS = (350, 380)       # one fiscal year, or the gap to the same quarter last year
TTM_SPAN_DAYS = (250, 290)   # end of quarter t-3 to end of quarter t
START_TOLERANCE_DAYS = 7     # "direct" fact may start a few days off the day after last quarter
ADD_UP_TOLERANCE = 0.005     # 0.5% (7A.5)


def _d(s: str) -> date:
    return date.fromisoformat(s)


def _days(a: date, b: date) -> int:
    return (b - a).days


def _between(n: int, bounds: tuple[int, int]) -> bool:
    return bounds[0] <= n <= bounds[1]


# ---------- periods and fiscal labels ----------

def report_periods(facts: dict[str, list[dict]]) -> list[dict]:
    """One entry per original 10-Q / 10-K: its period end, accession, form and fiscal label.

    A filing's period end = the latest `end` among its facts (its comparatives end earlier).
    """
    by_accn: dict[str, dict] = {}
    for rows in facts.values():
        for r in rows:
            if r.get("form") not in ("10-Q", "10-K"):
                continue
            e = by_accn.setdefault(r["accn"], {"end": r["end"], "form": r["form"],
                                               "fy": r.get("fy"), "fp": r.get("fp"),
                                               "filed": r.get("filed", "")})
            if r["end"] > e["end"]:
                e["end"] = r["end"]
    by_end: dict[str, dict] = {}
    for accn, e in by_accn.items():
        if e["end"] not in by_end or e["filed"] < by_end[e["end"]]["filed"]:
            by_end[e["end"]] = {**e, "accession": accn}
    out = []
    for end in sorted(by_end):
        e = by_end[end]
        fp = e["fp"]
        q = "Q4" if fp == "FY" else fp
        label = f"FY{e['fy']}-{q}" if e["fy"] and q in ("Q1", "Q2", "Q3", "Q4") else None
        out.append({"end": _d(end), "accession": e["accession"], "form": e["form"], "fiscal_period": label})
    return out


# ---------- picking values ----------

def _latest(rows: list[dict]) -> dict:
    return max(rows, key=lambda r: r.get("filed", ""))


def _source(r: dict, tag: str) -> dict:
    return {"tag": tag, "accn": r["accn"], "start": r.get("start"), "end": r["end"], "val": r["val"]}


def flow_value(rows: list[dict], tag: str, end: date, prev_end: date | None) -> dict | None:
    """Value of a flow item for the quarter (prev_end, end]."""
    ending = [r for r in rows if r.get("start") and _d(r["end"]) == end]
    # direct
    direct = []
    for r in ending:
        start = _d(r["start"])
        if prev_end is not None:
            if abs(_days(prev_end + timedelta(days=1), start)) <= START_TOLERANCE_DAYS:
                direct.append(r)
        elif _between(_days(start, end) + 1, QUARTER_DAYS):
            direct.append(r)
    if direct:
        r = _latest(direct)
        return {"value": r["val"], "tag": tag, "method": "direct", "sources": [_source(r, tag)]}
    # same start, ending this quarter and last quarter
    if prev_end is None:
        return None
    by_start: dict[str, list[dict]] = {}
    for r in ending:
        if _days(_d(r["start"]), end) + 1 <= YEAR_DAYS[1]:
            by_start.setdefault(r["start"], []).append(r)
    for start in sorted(by_start):  # earliest start = fiscal year start
        earlier = [r for r in rows if r.get("start") == start and _d(r["end"]) == prev_end]
        if earlier:
            a, b = _latest(by_start[start]), _latest(earlier)
            return {"value": a["val"] - b["val"], "tag": tag, "method": "ytd_difference",
                    "sources": [_source(a, tag), _source(b, tag)]}
    return None


def balance_value(rows: list[dict], tag: str, end: date) -> dict | None:
    at_end = [r for r in rows if not r.get("start") and _d(r["end"]) == end]
    if not at_end:
        return None
    r = _latest(at_end)
    return {"value": r["val"], "tag": tag, "method": "balance", "sources": [_source(r, tag)]}


def concept_value(facts: dict, concept: str, end: date, prev_end: date | None,
                  overrides: dict | None = None) -> dict | None:
    """First tag in the fallback list that has a value for this quarter (7A.1)."""
    for tag in tags_for(concept, overrides):
        rows = facts.get(tag, [])
        if not rows:
            continue
        v = flow_value(rows, tag, end, prev_end) if concept in FLOW else balance_value(rows, tag, end)
        if v is not None:
            return v
    return None


def annual_value(facts: dict, concept: str, end: date, overrides: dict | None = None) -> float | None:
    """Full-year figure ending at `end` (for the add-up check)."""
    for tag in tags_for(concept, overrides):
        rows = [r for r in facts.get(tag, []) if r.get("start") and _d(r["end"]) == end
                and _between(_days(_d(r["start"]), end) + 1, YEAR_DAYS)]
        if rows:
            return _latest(rows)["val"]
    return None


# ---------- metrics and grade ----------

def _pct_change(now, then):
    if now is None or then is None or then == 0:
        return None
    return (now - then) / abs(then) * 100


def grade(m: dict) -> tuple[str, list[str]]:
    """7A.4: first match wins. Returns (grade, triggers)."""
    cov = m["interest_coverage_ttm"]
    cov_num = cov if isinstance(cov, (int, float)) else None
    fcf, spread = m["fcf_margin_ttm_pct"], m["inventory_sales_spread_pct"]
    opm, rev = m["op_margin_yoy_bps"], m["revenue_growth_pct"]

    def hits(rules):
        return [f"{name} {value:g}" for name, value, test in rules if value is not None and test(value)]

    stressed = hits([("interest_coverage_ttm", cov_num, lambda v: v < 2.0),
                     ("fcf_margin_ttm_pct", fcf, lambda v: v < 0),
                     ("inventory_sales_spread_pct", spread, lambda v: v > 10)])
    if stressed:
        return "Stressed", stressed
    watch = hits([("interest_coverage_ttm", cov_num, lambda v: v < 4.0),
                  ("fcf_margin_ttm_pct", fcf, lambda v: v < 2.0),
                  ("op_margin_yoy_bps", opm, lambda v: v < -100),
                  ("revenue_growth_pct", rev, lambda v: v < 0),
                  ("inventory_sales_spread_pct", spread, lambda v: v > 5)])
    if watch:
        return "Watch", watch
    missing = [k for k in ("revenue_growth_pct", "op_margin_yoy_bps", "fcf_margin_ttm_pct") if m[k] is None]
    if missing:
        return "Insufficient data", [f"{k} missing" for k in missing]
    return "Strong", []


def build_health(group: str, xbrl: dict, overrides: dict | None = None) -> dict[str, dict]:
    """Health block for every reported quarter of one company: {period_end ISO: block}."""
    facts = xbrl.get("facts", {})
    periods = report_periods(facts)
    rows: list[dict] = []
    for i, p in enumerate(periods):
        prev = periods[i - 1]["end"] if i > 0 else None
        if prev is not None and not _between(_days(prev, p["end"]), QUARTER_DAYS):
            prev = None
        inputs = {c: concept_value(facts, c, p["end"], prev, overrides) for c in FLOW + BALANCE}
        rows.append({"period": p, "prev_end": prev, "inputs": inputs})

    def val(row, c):
        v = row["inputs"].get(c)
        return v["value"] if v else None

    out: dict[str, dict] = {}
    for i, row in enumerate(rows):
        p = row["period"]
        flags: list[str] = []
        reasons: dict[str, str] = {}

        # year-ago quarter
        ya = rows[i - 4] if i >= 4 and _between(_days(rows[i - 4]["period"]["end"], p["end"]), YEAR_DAYS) else None

        # trailing twelve months: this quarter and the 3 before, back to back
        ttm_rows = rows[i - 3:i + 1] if i >= 3 else []
        if not ttm_rows or not _between(_days(ttm_rows[0]["period"]["end"], p["end"]), TTM_SPAN_DAYS) \
                or any(r["prev_end"] is None for r in ttm_rows[1:]):
            ttm_rows = []

        def ttm(c):
            vals = [val(r, c) for r in ttm_rows]
            return sum(vals) if ttm_rows and None not in vals else None

        rev, opi = val(row, "revenue"), val(row, "operating_income")
        rev_ya = val(ya, "revenue") if ya else None
        opi_ya = val(ya, "operating_income") if ya else None

        revenue_growth = _pct_change(rev, rev_ya)
        if revenue_growth is None:
            reasons["revenue_growth_pct"] = "no year-ago quarter" if ya is None else "revenue missing"

        op_margin_yoy = None
        if None not in (rev, opi, rev_ya, opi_ya) and rev and rev_ya:
            op_margin_yoy = (opi / rev - opi_ya / rev_ya) * 10_000
        else:
            reasons["op_margin_yoy_bps"] = "no year-ago quarter" if ya is None else "revenue or operating income missing"

        rev_ttm, ocf_ttm, capex_ttm = ttm("revenue"), ttm("operating_cash_flow"), ttm("capex")
        fcf_margin = None
        if None not in (rev_ttm, ocf_ttm, capex_ttm) and rev_ttm:
            fcf_margin = (ocf_ttm - capex_ttm) / rev_ttm * 100
        else:
            reasons["fcf_margin_ttm_pct"] = "fewer than 4 back-to-back quarters" if not ttm_rows \
                else "cash flow, capex or revenue missing in a quarter"

        spread = None
        if group in RESTAURANT_GROUPS:
            reasons["inventory_sales_spread_pct"] = "restaurants: not used"
        else:
            inv_growth = _pct_change(val(row, "inventory"), val(ya, "inventory") if ya else None)
            if inv_growth is not None and revenue_growth is not None:
                spread = inv_growth - revenue_growth
            else:
                reasons["inventory_sales_spread_pct"] = "inventory or revenue growth missing"

        opi_ttm, int_ttm = ttm("operating_income"), ttm("interest_expense")
        coverage: float | str | None = None
        if int_ttm is not None and int_ttm <= 0:
            coverage = "no_debt"
        elif int_ttm is not None and opi_ttm is not None:
            coverage = round(opi_ttm / int_ttm, 1)
        elif int_ttm is None and val(row, "debt") == 0:
            coverage = "no_debt"
        else:
            reasons["interest_coverage_ttm"] = "interest expense not reported for 4 quarters" \
                if int_ttm is None else "operating income missing"

        metrics = {
            "revenue_growth_pct": None if revenue_growth is None else round(revenue_growth, 1),
            "op_margin_yoy_bps": None if op_margin_yoy is None else round(op_margin_yoy),
            "fcf_margin_ttm_pct": None if fcf_margin is None else round(fcf_margin, 1),
            "inventory_sales_spread_pct": None if spread is None else round(spread, 1),
            "interest_coverage_ttm": coverage,
        }

        # ---- checks (7A.5) ----
        if metrics["revenue_growth_pct"] is not None and abs(metrics["revenue_growth_pct"]) > 60:
            flags.append(f"implausible revenue_growth_pct {metrics['revenue_growth_pct']}")
        if rev and opi is not None and not -50 <= opi / rev * 100 <= 60:
            flags.append(f"implausible operating margin {opi / rev * 100:.1f}%")
        if i > 0:
            for c in FLOW + ["inventory"]:  # debt is only a helper for "no_debt"; companies switch its tag often
                now_v, before_v = row["inputs"].get(c), rows[i - 1]["inputs"].get(c)
                if now_v and before_v and now_v["tag"] != before_v["tag"]:
                    flags.append(f"tag changed for {c}: {before_v['tag']} -> {now_v['tag']}")
        add_up = None
        if p["form"] == "10-K" and len(ttm_rows) == 4:
            annual = annual_value(facts, "revenue", p["end"], overrides)
            quarters = [val(r, "revenue") for r in ttm_rows]
            if annual and None not in quarters:
                diff = abs(sum(quarters) - annual) / annual
                add_up = {"quarters_sum": sum(quarters), "annual": annual, "ok": diff <= ADD_UP_TOLERANCE}
                if not add_up["ok"]:
                    flags.append(f"quarters don't add up: Q1-Q4 revenue {sum(quarters):,.0f} vs year {annual:,.0f}")

        g, triggers = grade(metrics)
        out[p["end"].isoformat()] = {
            "fiscal_period": p["fiscal_period"],
            "accession": p["accession"],
            "form": p["form"],
            **metrics,
            "grade": g,
            "triggers": triggers,
            "xbrl_tags_used": {c: v["tag"] for c, v in row["inputs"].items() if v},
            "inputs": {c: v for c, v in row["inputs"].items() if v},
            "ttm": {"revenue": rev_ttm, "operating_income": opi_ttm, "operating_cash_flow": ocf_ttm,
                    "capex": capex_ttm, "interest_expense": int_ttm} if ttm_rows else None,
            "year_ago_period_end": ya["period"]["end"].isoformat() if ya else None,
            "add_up_check": add_up,
            "not_computed": dict(sorted(reasons.items())),
            "flags": flags,
        }
    return out


def match_period(health: dict[str, dict], period_end: str, tolerance_days: int = 3) -> dict | None:
    """Health block for an extracted quarter (same period end, or within a few days)."""
    if period_end in health:
        return health[period_end]
    target = _d(period_end)
    close = [k for k in health if abs(_days(_d(k), target)) <= tolerance_days]
    return health[min(close, key=lambda k: abs(_days(_d(k), target)))] if close else None
