"""Peer comparison, badges (spec 4.2, 7) and the quarter file (spec 8.1). No network."""

from __future__ import annotations

from turnout.compute.badges import STABLE, apply_badges, classify
from turnout.compute.cpi import CORE_GOODS, FOOD_AWAY, FOOD_HOME
from turnout.compute.peers import apply_peer_deltas, group_medians
from turnout.publish.build_json import build_quarter


def _q(comp=1.0, traffic=0.5, ticket=0.5, spread=None, real_ticket=None, margin_yoy=None,
       nug=None, derived_ticket=False, label="2026-Q3", end="2026-09-29"):
    return {
        "calendar_quarter": label,
        "period_end_date": end,
        "metrics": {"comp_sales_pct": comp, "comp_traffic_pct": traffic, "comp_ticket_pct": ticket,
                    "ticket_is_derived": derived_ticket, "ending_units": 100, "margin_pct": 15.0,
                    "margin_basis": "gaap", "margin_type": "gross"},
        "derived": {"net_unit_growth_pct": nug, "margin_yoy_bps": margin_yoy,
                    "price_masking_spread": spread, "real_ticket_growth_pct": real_ticket},
        "not_computed": {}, "notes": [], "flags": [], "excluded_inputs": {},
        "provenance": {}, "cpi": None,
    }


def _h(ticker, group, quarters, tier="core"):
    return {"ticker": ticker, "company_name": ticker, "cik": "0", "group": group,
            "segment": "", "tier": tier, "quarters": quarters}


# ---------- badges ----------

def test_structural_distress_wins_and_lists_also_matched():
    r = classify(_q(comp=0.5, traffic=-2.5, spread=4.0, margin_yoy=-80))
    assert r["badge"] == "Structural Distress"
    assert r["tags"] == ["also: Price-Masking"]


def test_price_masking_warning():
    assert classify(_q(comp=0.4, traffic=-3.3, spread=7.1))["badge"] == "Price-Masking Warning"


def test_price_masking_needs_positive_comp():
    assert classify(_q(comp=-1.4, traffic=-2.9, spread=4.5, margin_yoy=30))["badge"] == STABLE


def test_true_compounder():
    r = classify(_q(traffic=1.8, real_ticket=0.7, margin_yoy=0))
    assert r["badge"] == "True Compounder"


def test_traffic_share_stealer_when_real_ticket_not_positive():
    assert classify(_q(traffic=3.0, real_ticket=-0.3, margin_yoy=-70))["badge"] == "Traffic Share Stealer"


def test_thresholds_are_strict():
    # traffic exactly 1.5 is not "> 1.5"
    assert classify(_q(traffic=1.5, real_ticket=1.0, margin_yoy=10))["badge"] == STABLE


def test_null_input_means_rule_cannot_match():
    # strong traffic but no CPI -> neither Compounder nor Stealer can fire
    assert classify(_q(traffic=2.6, real_ticket=None, margin_yoy=10))["badge"] == STABLE
    # distress needs margin change; without it, falls through to Price-Masking
    assert classify(_q(comp=0.4, traffic=-3.3, spread=7.1, margin_yoy=None))["badge"] == "Price-Masking Warning"


def test_no_traffic_gives_insufficient_data_tag():
    r = classify(_q(traffic=None, ticket=None))
    assert r["badge"] == STABLE and "Insufficient data" in r["tags"]


def test_cannibalization_and_derived_ticket_tags():
    r = classify(_q(comp=-1.4, traffic=-2.9, spread=4.5, margin_yoy=30, nug=7.6, derived_ticket=True))
    assert r["tags"] == ["Cannibalization Alert", "Derived Ticket"]


def test_watch_list_chains_get_no_badge():
    h = _h("JACK", "limited_service", [_q()], tier="watch")
    apply_badges([h])
    assert h["quarters"][0]["derived"]["badge"] is None


# ---------- peers ----------

def _group(*comps, group="full_service"):
    return [_h(f"C{i}", group, [_q(comp=c)]) for i, c in enumerate(comps)]


def test_peer_delta_excludes_the_chain_itself():
    hs = _group(4.3, 1.0, 2.0, 3.0)
    apply_peer_deltas(hs)
    q = hs[0]["quarters"][0]
    assert q["derived"]["peer_share_delta_pct"] == 2.3  # 4.3 - median(1, 2, 3)
    assert q["peers"]["tickers"] == ["C1", "C2", "C3"]


def test_fewer_than_three_peers_is_null_with_reason():
    hs = _group(4.3, 1.0, 2.0)
    apply_peer_deltas(hs)
    q = hs[0]["quarters"][0]
    assert q["derived"]["peer_share_delta_pct"] is None
    assert q["not_computed"]["peer_share_delta_pct"] == "only 2 peer(s) with data in full_service (need 3)"


def test_peers_only_from_same_group_quarter_and_core_tier():
    hs = _group(4.3, 1.0, 2.0)
    hs.append(_h("OTHER", "home_specialty", [_q(comp=9.0)]))
    hs.append(_h("WATCH", "full_service", [_q(comp=9.0)], tier="watch"))
    hs.append(_h("LATE", "full_service", [_q(comp=9.0, label="2026-Q2", end="2026-06-30")]))
    apply_peer_deltas(hs)
    assert hs[0]["quarters"][0]["derived"]["peer_share_delta_pct"] is None


def test_peer_with_missing_comp_does_not_count():
    hs = _group(4.3, 1.0, 2.0, None)
    apply_peer_deltas(hs)
    assert hs[0]["quarters"][0]["derived"]["peer_share_delta_pct"] is None


def test_group_medians_include_every_chain():
    assert group_medians(_group(4.3, 1.0, 2.0), "2026-Q3") == {"full_service": {"comp_sales_pct": 2.0, "n": 3}}


# ---------- quarter file ----------

def _levels(yoy):
    return {**{f"2025-{m:02d}": 100.0 for m in range(1, 13)},
            **{f"2026-{m:02d}": 100.0 * (1 + yoy / 100) for m in range(1, 13)}}


def test_build_quarter_shape():
    txrh = _h("TXRH", "full_service", [_q(comp=4.3, traffic=0.7, ticket=3.6, spread=2.9,
                                          real_ticket=0.2, margin_yoy=30)])
    wmt = _h("WMT", "mass_club_value", [_q(label="2026-Q2", end="2026-07-31")])
    hs = [txrh, wmt]
    apply_peer_deltas(hs)
    apply_badges(hs)
    cpi = {FOOD_AWAY: _levels(3.4), FOOD_HOME: _levels(3.0), CORE_GOODS: _levels(1.0)}
    out = build_quarter(hs, "2026-Q3", cpi)

    assert out["calendar_quarter"] == "2026-Q3"
    assert out["macro"]["cpi_yoy"] == {"food_away_from_home": 3.4, "mass_club_value": 2.0, "core_goods": 1.0}
    assert [c["ticker"] for c in out["core"]] == ["TXRH"]
    assert out["not_yet_reported"] == [{"ticker": "WMT", "latest_calendar_quarter": "2026-Q2"}]
    entry = out["core"][0]
    assert entry["derived"]["badge"] == STABLE
    assert entry["derived"]["margin_yoy_bps"] == 30
    assert entry["health"] is None and entry["fiscal_period"] is None
    assert out["peer_medians"] == {"full_service": {"comp_sales_pct": 4.3, "n": 1}}
