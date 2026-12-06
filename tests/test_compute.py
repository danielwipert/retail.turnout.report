"""Phase 3: calendar alignment and derived signals. Pure arithmetic, no network."""

from __future__ import annotations

from datetime import date

from turnout.compute.calendar import align, majority_quarter, period_start, year_ago
from turnout.compute.derive import build_history
from turnout.universe import Chain


# ---------- calendar ----------

def test_spec_example_nrf_q3_maps_to_calendar_q3():
    # Spec 6.3: NRF Q3 Aug 3 - Nov 1, 2026 -> 2026-Q3
    assert majority_quarter(date(2026, 8, 3), date(2026, 11, 1)) == "2026-Q3"


def test_walmart_quarter_ending_july_is_q2():
    # May 1 - Jul 31: 61 of 92 days are in Q2
    assert majority_quarter(date(2026, 5, 1), date(2026, 7, 31)) == "2026-Q2"


def test_quarter_ending_just_after_new_year_belongs_to_q4():
    # TXRH-style quarter ending Dec 30 vs. a 52/53-week year ending Jan 1
    assert majority_quarter(date(2025, 10, 3), date(2026, 1, 1)) == "2025-Q4"


def test_sixteen_week_quarter_uses_majority():
    # 112 days, May 12 - Aug 31: most days in Q3
    assert majority_quarter(date(2025, 5, 12), date(2025, 8, 31)) == "2025-Q3"


def test_exact_tie_goes_to_quarter_holding_period_end():
    # Mar 2 - Apr 30: 30 days in Q1, 30 days in Q2
    assert majority_quarter(date(2025, 3, 2), date(2025, 4, 30)) == "2025-Q2"


def test_period_start_from_previous_quarter():
    start, basis = period_start(date(2026, 9, 29), date(2026, 6, 30))
    assert (start, basis) == (date(2026, 7, 1), "previous_period_end")


def test_period_start_assumed_when_no_previous_or_gap():
    assert period_start(date(2026, 9, 29), None) == (date(2026, 7, 1), "assumed_13_weeks")
    # previous quarter missing from our data (gap ~6 months) -> assume 13 weeks
    assert period_start(date(2026, 9, 29), date(2026, 3, 31))[1] == "assumed_13_weeks"


def test_align_labels_each_quarter():
    out = align([date(2026, 6, 30), date(2026, 3, 31), date(2026, 9, 29)])
    assert [out[d]["calendar_quarter"] for d in sorted(out)] == ["2026-Q1", "2026-Q2", "2026-Q3"]
    assert out[date(2026, 3, 31)]["start_basis"] == "assumed_13_weeks"
    assert out[date(2026, 9, 29)]["days"] == 91


def test_year_ago():
    assert year_ago("2026-Q3") == "2025-Q3"


# ---------- derived signals ----------

CHAIN = Chain(ticker="TST", name="Test Co", tier="core", group="full_service")


def _field(value, status="verified", **extra):
    return {"value": value, "quote": f"q {value}", "source": "press_release", "status": status, **extra}


def _quarter(end, comp=1.0, traffic=0.5, ticket=0.5, units=100, margin=15.0, **overrides):
    fields = {
        "comp_sales_pct": _field(comp),
        "comp_traffic_pct": _field(traffic),
        "comp_ticket_pct": _field(ticket),
        "ending_units": _field(units),
        "margin_pct": _field(margin, basis="gaap"),
    }
    fields.update(overrides)
    return {"ticker": "TST", "period_end": end, "fields": fields,
            "earnings_8k_accession": "8K-ACC", "periodic_accession": "10Q-ACC"}


def _eight_quarters(**latest_overrides):
    ends = ["2024-12-31", "2025-04-01", "2025-07-01", "2025-09-30",
            "2025-12-30", "2026-03-31", "2026-06-30", "2026-09-29"]
    qs = [_quarter(e, units=100 + i * 2, margin=15.0 + i * 0.1) for i, e in enumerate(ends)]
    qs[-1] = _quarter(ends[-1], units=114, margin=15.7, **latest_overrides)
    return qs


def _latest(history):
    return history["quarters"][-1]


def test_yoy_signals_and_spread():
    h = build_history(CHAIN, _eight_quarters(comp_traffic_pct=_field(0.7), comp_ticket_pct=_field(3.6)))
    q = _latest(h)
    assert q["calendar_quarter"] == "2026-Q3"
    assert q["year_ago_period_end"] == "2025-09-30"
    assert q["derived"]["net_unit_growth_pct"] == round((114 - 106) / 106 * 100, 1)
    assert q["derived"]["margin_yoy_bps"] == 40  # 15.7 - 15.3
    assert q["derived"]["price_masking_spread"] == 2.9
    assert q["not_computed"] == {"real_ticket_growth_pct": "CPI not loaded (run fetch-cpi)"}
    assert q["metrics"]["margin_type"] == "restaurant_level"
    assert q["provenance"]["comp_sales_pct"]["accession"] == "8K-ACC"


def test_first_year_has_no_yoy():
    h = build_history(CHAIN, _eight_quarters())
    first = h["quarters"][0]
    assert first["derived"]["margin_yoy_bps"] is None
    assert first["not_computed"]["margin_yoy_bps"] == "no year-ago quarter"
    assert "start_date_assumed" in first["flags"]


def test_flagged_value_is_not_used():
    h = build_history(CHAIN, _eight_quarters(ending_units=_field(664, status="flagged", review_issue=7)))
    q = _latest(h)
    assert q["metrics"]["ending_units"] is None
    assert q["derived"]["net_unit_growth_pct"] is None
    assert q["not_computed"]["net_unit_growth_pct"] == "store count missing this quarter"
    assert q["excluded_inputs"]["ending_units"]["review_issue"] == 7
    assert "ending_units" not in q["provenance"]


def test_approved_value_is_used():
    h = build_history(CHAIN, _eight_quarters(ending_units=_field(737, status="approved_manual")))
    assert _latest(h)["metrics"]["ending_units"] == 737


def test_missing_traffic_means_no_spread_and_derived_ticket_is_marked():
    h = build_history(CHAIN, _eight_quarters(
        comp_traffic_pct={"value": None, "status": "missing"},
        comp_ticket_pct=_field(2.0, status="derived")))
    q = _latest(h)
    assert q["derived"]["price_masking_spread"] is None
    assert q["not_computed"]["price_masking_spread"] == "traffic missing"
    assert q["metrics"]["ticket_is_derived"] is True


def test_margin_basis_change_is_noted_not_hidden():
    h = build_history(CHAIN, _eight_quarters(margin_pct=_field(15.7, basis="adjusted")))
    q = _latest(h)
    assert q["derived"]["margin_yoy_bps"] == 40
    assert q["notes"] == ["margin basis differs: adjusted now vs gaap a year ago"]


def test_missing_year_ago_quarter_gives_null_with_reason():
    qs = _eight_quarters()
    del qs[3]  # drop 2025-09-30
    q = _latest(build_history(CHAIN, qs))
    assert q["year_ago_period_end"] is None
    assert q["derived"]["net_unit_growth_pct"] is None
    assert q["not_computed"]["margin_yoy_bps"] == "no year-ago quarter"


def test_retail_group_gets_gross_margin_type():
    chain = Chain(ticker="TST", name="Test Co", tier="core", group="home_specialty")
    assert _latest(build_history(chain, _eight_quarters()))["metrics"]["margin_type"] == "gross"
