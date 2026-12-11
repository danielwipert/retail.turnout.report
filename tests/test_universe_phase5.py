"""Phase 5: watch-list chains through compute, and the universe test report. No network."""

from __future__ import annotations

from turnout.compute import universe_report
from turnout.compute.badges import apply_badges
from turnout.compute.derive import build_history
from turnout.compute.peers import apply_peer_deltas
from turnout.publish.build_json import build_quarter
from turnout.universe import Chain

ENDS = ["2025-12-30", "2026-03-31", "2026-06-30", "2026-09-29"]


def _f(value, status="verified", **extra):
    return {"value": value, "status": status, "quote": f"q {value}", "source": "press_release", **extra}


def _core(end, traffic=_f(0.7), ticket=_f(3.6)):
    return {"period_end": end, "fields": {
        "comp_sales_pct": _f(4.3), "comp_traffic_pct": traffic, "comp_ticket_pct": ticket,
        "ending_units": _f(700), "margin_pct": _f(15.0)}}


def _watch(end, traffic="down", ticket="up", comp=_f(-1.1)):
    return {"period_end": end, "fields": {
        "comp_sales_pct": comp,
        "traffic_direction": _f(traffic) if traffic else {"value": None, "status": "missing"},
        "ticket_direction": _f(ticket) if ticket else {"value": None, "status": "missing"}}}


CORE = Chain(ticker="TXRH", name="Texas Roadhouse", tier="core", group="full_service")
WATCH = Chain(ticker="JACK", name="Jack in the Box", tier="watch", group="limited_service")


# ---------- watch list through compute ----------

def test_watch_history_keeps_comp_and_directions_only():
    h = build_history(WATCH, [_watch(e) for e in ENDS])
    q = h["quarters"][-1]
    assert q["metrics"] == {"comp_sales_pct": -1.1, "traffic_direction": "down", "ticket_direction": "up"}
    assert q["derived"] == {}
    assert q["provenance"]["traffic_direction"]["quote"] == "q down"


def test_watch_ignores_bad_direction_words_and_flagged_values():
    h = build_history(WATCH, [_watch(ENDS[0], traffic="sideways", comp=_f(-1.1, status="flagged", review_issue=9))])
    q = h["quarters"][0]
    assert q["metrics"]["traffic_direction"] is None
    assert q["metrics"]["comp_sales_pct"] is None
    assert q["excluded_inputs"]["comp_sales_pct"]["review_issue"] == 9


def test_watch_chain_lands_in_watch_list_not_core():
    core = build_history(CORE, [_core(e) for e in ENDS])
    watch = build_history(WATCH, [_watch(e) for e in ENDS])
    hs = [core, watch]
    apply_peer_deltas(hs)
    apply_badges(hs)
    assert "badge" not in watch["quarters"][-1]["derived"]
    out = build_quarter(hs, "2026-Q3", None)
    assert [c["ticker"] for c in out["core"]] == ["TXRH"]
    assert out["watch_list"][0]["ticker"] == "JACK"
    assert out["watch_list"][0]["traffic_direction"] == "down"
    assert out["watch_list"][0]["quotes"]["comp_sales_pct"] == "q -1.1"
    assert out["peer_medians"] == {"full_service": {"comp_sales_pct": 4.3, "n": 1}}  # watch comp not in medians


# ---------- universe test report ----------

def test_core_pass():
    e = universe_report.evaluate(CORE, [_core(x) for x in ENDS])
    assert e["verdict"] == "pass" and e["reasons"] == []


def test_core_fail_only_in_q4_is_noted():
    results = [_core(ENDS[0], traffic={"value": None, "status": "missing"}, ticket={"value": None, "status": "missing"})] \
        + [_core(x) for x in ENDS[1:]]
    e = universe_report.evaluate(CORE, results, {ENDS[0]: True})
    assert e["verdict"] == "fail"
    assert e["fails_only_in_q4"] is True
    assert e["reasons"][0] == "traffic missing (2025-12-30, fiscal Q4)"
    assert e["would_pass_watch_rule"] is False  # comp alone isn't enough in that quarter


def test_derived_ticket_does_not_count():
    results = [_core(x, ticket=_f(3.6, status="derived")) for x in ENDS]
    e = universe_report.evaluate(CORE, results)
    assert e["verdict"] == "fail"
    assert e["would_pass_watch_rule"] is True  # comp + traffic stated every quarter


def test_flagged_value_means_pending_review():
    results = [_core(ENDS[0], traffic=_f(0.7, status="flagged", review_issue=12))] + [_core(x) for x in ENDS[1:]]
    e = universe_report.evaluate(CORE, results)
    assert e["verdict"] == "pending review"
    assert e["quarters"][0]["review_issues"] == [12]


def test_not_enough_quarters():
    assert universe_report.evaluate(CORE, [_core(x) for x in ENDS[:2]])["verdict"] == "not enough quarters"
    assert universe_report.evaluate(WATCH, [])["verdict"] == "not enough quarters"


def test_watch_rule_needs_comp_and_one_direction():
    assert universe_report.evaluate(WATCH, [_watch(x, traffic=None) for x in ENDS])["verdict"] == "pass"
    assert universe_report.evaluate(WATCH, [_watch(x, traffic=None, ticket=None) for x in ENDS])["verdict"] == "fail"


def test_report_markdown_lists_every_chain():
    evs = [universe_report.evaluate(CORE, [_core(x) for x in ENDS]),
           universe_report.evaluate(WATCH, [])]
    md = universe_report.report_markdown(evs)
    assert "| TXRH | core | full_service | **pass** |" in md
    assert "| JACK | watch | limited_service | **not enough quarters** |" in md
    assert "**Totals:** core pass: 1, watch not enough quarters: 1" in md


def test_select_accepts_group_names():
    from turnout.universe import select
    chains = [CORE, WATCH, Chain(ticker="WMT", name="Walmart", tier="core", group="mass_club_value")]
    assert {c.ticker for c in select(chains, ["full_service", "WMT"])} == {"TXRH", "WMT"}
    assert {c.ticker for c in select(chains, ["LIMITED_SERVICE"])} == {"JACK"}
