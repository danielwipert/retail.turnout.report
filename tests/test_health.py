"""Company Health (spec 7A): quarter math, metrics, grade, checks. No network.

The fixture is a made-up calendar-year company filing the way real companies do:
10-Qs report 3-month income items (plus 6/9-month YTD) and YTD cash flow; the 10-K
reports only full-year figures, so Q4 must be derived.
"""

from __future__ import annotations

from datetime import date, timedelta

from turnout.compute.health import build_health, flow_value, grade, match_period, report_periods
from turnout.sources.xbrl import trim

REV = {2024: [100, 110, 120, 130], 2025: [110, 121, 132, 143], 2026: [121]}
QEND = ["03-31", "06-30", "09-30", "12-31"]
QSTART = ["01-01", "04-01", "07-01", "10-01"]


def _fact(start, end, val, year, q):
    form = "10-K" if q == 4 else "10-Q"
    fp = "FY" if q == 4 else f"Q{q}"
    filed = (date.fromisoformat(end) + timedelta(days=30)).isoformat()
    f = {"end": end, "val": val, "accn": f"acc-{year}-Q{q}", "fy": year, "fp": fp, "form": form, "filed": filed}
    if start:
        f["start"] = start
    return f


def company(inventory_2025=60, interest=2.0, revenue_tag_switch=False):
    facts = {"Revenues": [], "OperatingIncomeLoss": [], "NetCashProvidedByUsedInOperatingActivities": [],
             "PaymentsToAcquirePropertyPlantAndEquipment": [], "InventoryNet": [], "InterestExpense": []}
    for year, revs in REV.items():
        for i, r in enumerate(revs):
            q = i + 1
            end, qstart, ystart = f"{year}-{QEND[i]}", f"{year}-{QSTART[i]}", f"{year}-01-01"
            ytd = revs[:q]
            rev_tag = "RevenueFromContractWithCustomerExcludingAssessedTax" \
                if revenue_tag_switch and year == 2026 else "Revenues"
            facts.setdefault(rev_tag, [])
            if q < 4:
                facts[rev_tag].append(_fact(qstart, end, r, year, q))
                facts["OperatingIncomeLoss"].append(_fact(qstart, end, r * 0.1, year, q))
                facts["InterestExpense"].append(_fact(qstart, end, interest, year, q))
                if q > 1:
                    facts[rev_tag].append(_fact(ystart, end, sum(ytd), year, q))
                    facts["OperatingIncomeLoss"].append(_fact(ystart, end, sum(ytd) * 0.1, year, q))
                    facts["InterestExpense"].append(_fact(ystart, end, interest * q, year, q))
            else:  # 10-K: full year only
                facts[rev_tag].append(_fact(ystart, end, sum(revs), year, 4))
                facts["OperatingIncomeLoss"].append(_fact(ystart, end, sum(revs) * 0.1, year, 4))
                facts["InterestExpense"].append(_fact(ystart, end, interest * 4, year, 4))
            # cash flow is always year-to-date
            facts["NetCashProvidedByUsedInOperatingActivities"].append(_fact(ystart, end, sum(ytd) * 0.15, year, q))
            facts["PaymentsToAcquirePropertyPlantAndEquipment"].append(_fact(ystart, end, sum(ytd) * 0.05, year, q))
            inv = 50 if year == 2024 else inventory_2025 if year == 2025 else 66
            facts["InventoryNet"].append(_fact(None, end, inv, year, q))
    return {"facts": {t: rows for t, rows in facts.items() if rows}}


def test_report_periods_and_fiscal_labels():
    periods = report_periods(company()["facts"])
    assert [p["end"].isoformat() for p in periods][:4] == ["2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31"]
    assert periods[3]["fiscal_period"] == "FY2024-Q4" and periods[3]["form"] == "10-K"
    assert periods[-1]["fiscal_period"] == "FY2026-Q1"


def test_q4_is_full_year_minus_nine_months():
    h = build_health("home_specialty", company())
    q4 = h["2025-12-31"]["inputs"]["revenue"]
    assert q4["value"] == 143 and q4["method"] == "ytd_difference"
    assert [s["accn"] for s in q4["sources"]] == ["acc-2025-Q4", "acc-2025-Q3"]


def test_cash_flow_quarter_is_ytd_difference_and_q1_as_is():
    h = build_health("home_specialty", company())
    assert round(h["2025-06-30"]["inputs"]["operating_cash_flow"]["value"], 2) == round(121 * 0.15, 2)
    assert h["2025-03-31"]["inputs"]["operating_cash_flow"]["method"] == "direct"


def test_metrics_for_fy2025_q4_retail():
    b = build_health("home_specialty", company())["2025-12-31"]
    assert b["fiscal_period"] == "FY2025-Q4"
    assert b["revenue_growth_pct"] == 10.0          # 143 vs 130
    assert b["op_margin_yoy_bps"] == 0               # 10% both years
    assert b["fcf_margin_ttm_pct"] == 10.0           # (15% - 5%) of TTM revenue
    assert b["inventory_sales_spread_pct"] == 10.0   # inventory +20% vs revenue +10%
    assert b["interest_coverage_ttm"] == 6.3         # 50.6 / 8
    assert b["grade"] == "Watch" and b["triggers"] == ["inventory_sales_spread_pct 10"]
    assert b["add_up_check"]["ok"] is True


def test_restaurants_skip_inventory_and_can_be_strong():
    b = build_health("full_service", company())["2025-12-31"]
    assert b["inventory_sales_spread_pct"] is None
    assert b["not_computed"]["inventory_sales_spread_pct"] == "restaurants: not used"
    assert b["grade"] == "Strong"


def test_first_year_has_no_yoy_and_is_insufficient():
    b = build_health("full_service", company())["2024-06-30"]
    assert b["revenue_growth_pct"] is None and b["fcf_margin_ttm_pct"] is None
    assert b["grade"] == "Insufficient data"


def test_zero_interest_means_no_debt():
    b = build_health("full_service", company(interest=0.0))["2025-12-31"]
    assert b["interest_coverage_ttm"] == "no_debt"


def test_tag_change_is_flagged():
    b = build_health("full_service", company(revenue_tag_switch=True))["2026-03-31"]
    assert b["xbrl_tags_used"]["revenue"] == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert any(f.startswith("tag changed for revenue") for f in b["flags"])


def test_quarters_that_dont_add_up_are_flagged():
    # Q4 is derived from the 9-month figure, so Q1+Q2+Q3+Q4 only misses the year when a
    # quarter's own figure disagrees with the YTD figures. Make Q3's 3-month value wrong.
    c = company()
    for f in c["facts"]["Revenues"]:
        if f["end"] == "2025-09-30" and f["start"] == "2025-07-01":
            f["val"] = 140  # 8 more than the 9-month YTD implies
    b = build_health("full_service", c)["2025-12-31"]
    assert b["add_up_check"]["ok"] is False
    assert any("don't add up" in f for f in b["flags"])


def test_latest_filed_value_wins_for_restated_period():
    rows = [
        {"start": "2025-01-01", "end": "2025-03-31", "val": 100, "accn": "orig", "filed": "2025-04-30"},
        {"start": "2025-01-01", "end": "2025-03-31", "val": 98, "accn": "restated", "filed": "2026-04-30"},
    ]
    v = flow_value(rows, "Revenues", date(2025, 3, 31), date(2024, 12, 31))
    assert v["value"] == 98 and v["sources"][0]["accn"] == "restated"


def test_grade_rules():
    base = {"revenue_growth_pct": 3.0, "op_margin_yoy_bps": 10, "fcf_margin_ttm_pct": 5.0,
            "inventory_sales_spread_pct": None, "interest_coverage_ttm": 8.0}
    assert grade(base) == ("Strong", [])
    assert grade({**base, "interest_coverage_ttm": 1.5}) == ("Stressed", ["interest_coverage_ttm 1.5"])
    assert grade({**base, "fcf_margin_ttm_pct": -0.5})[0] == "Stressed"
    assert grade({**base, "revenue_growth_pct": -1.2}) == ("Watch", ["revenue_growth_pct -1.2"])
    assert grade({**base, "op_margin_yoy_bps": -150})[0] == "Watch"
    assert grade({**base, "interest_coverage_ttm": "no_debt"}) == ("Strong", [])
    assert grade({**base, "fcf_margin_ttm_pct": None})[0] == "Insufficient data"


def test_match_period_allows_a_few_days():
    h = {"2026-09-27": {"x": 1}}
    assert match_period(h, "2026-09-29") == {"x": 1}
    assert match_period(h, "2026-10-15") is None


def test_trim_keeps_only_used_tags_and_periodic_forms():
    raw = {"cik": 1, "entityName": "Test", "facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            {"start": "2026-01-01", "end": "2026-03-31", "val": 1, "accn": "a", "form": "10-Q", "fy": 2026, "fp": "Q1"},
            {"start": "2026-01-01", "end": "2026-03-31", "val": 1, "accn": "b", "form": "8-K"},
        ]}},
        "Goodwill": {"units": {"USD": [{"end": "2026-03-31", "val": 5, "accn": "a", "form": "10-Q"}]}},
    }}}
    t = trim(raw)
    assert list(t["facts"]) == ["Revenues"] and len(t["facts"]["Revenues"]) == 1
    assert trim(raw, {"revenue": ["Goodwill"]})["facts"].keys() == {"Goodwill", "Revenues"}


def test_health_flows_into_history_and_quarter_file():
    from turnout.compute.badges import apply_badges
    from turnout.compute.derive import build_history
    from turnout.compute.peers import apply_peer_deltas
    from turnout.publish.build_json import build_quarter
    from turnout.universe import Chain

    chain = Chain(ticker="TST", name="Test", tier="core", group="full_service")
    fields = {k: {"value": v, "status": "verified"} for k, v in
              {"comp_sales_pct": 2.0, "comp_traffic_pct": 1.0, "comp_ticket_pct": 1.0,
               "ending_units": 100, "margin_pct": 15.0}.items()}
    h = build_history(chain, [{"period_end": "2025-12-31", "fields": fields}])
    health = build_health(h["group"], company())
    q = h["quarters"][0]
    q["health"] = match_period(health, q["period_end_date"])
    q["fiscal_period"] = q["health"]["fiscal_period"]
    apply_peer_deltas([h])
    apply_badges([h])
    entry = build_quarter([h], "2025-Q4", None)["core"][0]
    assert entry["fiscal_period"] == "FY2025-Q4"
    assert entry["health"]["grade"] == "Strong"
    assert entry["health"]["revenue_growth_pct"] == 10.0
    assert "inputs" not in entry["health"]  # full detail stays in data/history


def test_debt_tag_switch_is_not_flagged():
    c = company()
    c["facts"]["LongTermDebt"] = [_fact(None, "2025-09-30", 10, 2025, 3)]
    c["facts"]["LongTermDebtNoncurrent"] = [_fact(None, "2025-12-31", 10, 2025, 4)]
    b = build_health("full_service", c)["2025-12-31"]
    assert not any("debt" in f for f in b["flags"])
