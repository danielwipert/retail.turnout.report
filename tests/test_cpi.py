"""CPI deflators (spec 6.1, decision O-1) and the FRED client. No network."""

from __future__ import annotations

import httpx
import pytest

from turnout.compute.cpi import CORE_GOODS, FOOD_AWAY, FOOD_HOME, group_cpi, monthly_yoy, quarterly_yoy
from turnout.compute.derive import build_history
from turnout.config import ConfigError
from turnout.sources.fred import FredHttp
from turnout.universe import Chain


def _levels(base: float, yoy_pct: float, year: int = 2026) -> dict[str, float]:
    """Index levels for last year (= base) and this year (= base grown by yoy_pct)."""
    out = {}
    for m in range(1, 13):
        out[f"{year - 1}-{m:02d}"] = base
        out[f"{year}-{m:02d}"] = base * (1 + yoy_pct / 100)
    return out


def test_monthly_and_quarterly_yoy():
    levels = {"2025-07": 100.0, "2025-08": 100.0, "2025-09": 100.0,
              "2026-07": 103.0, "2026-08": 102.0, "2026-09": 104.0}
    assert monthly_yoy(levels, "2026-07") == pytest.approx(3.0)
    assert quarterly_yoy(levels, "2026-Q3") == pytest.approx(3.0)  # (3 + 2 + 4) / 3


def test_quarter_with_a_missing_month_is_null():
    levels = {"2025-07": 100.0, "2025-08": 100.0, "2025-09": 100.0,
              "2026-07": 103.0, "2026-08": 102.0}  # September not published yet
    assert quarterly_yoy(levels, "2026-Q3") is None


def test_restaurant_groups_use_food_away_from_home():
    cpi = {FOOD_AWAY: _levels(300, 3.4)}
    for group in ("limited_service", "full_service"):
        d = group_cpi(cpi, group, "2026-Q3")
        assert d["cpi_yoy_pct"] == 3.4
        assert d["parts"][0]["series"] == FOOD_AWAY


def test_mass_club_value_is_a_50_50_blend():
    cpi = {FOOD_HOME: _levels(300, 3.0), CORE_GOODS: _levels(150, 1.0)}
    d = group_cpi(cpi, "mass_club_value", "2026-Q3")
    assert d["cpi_yoy_pct"] == 2.0
    assert [p["weight"] for p in d["parts"]] == [0.5, 0.5]


def test_blend_is_null_if_either_part_is_missing():
    assert group_cpi({FOOD_HOME: _levels(300, 3.0)}, "mass_club_value", "2026-Q3") is None


def test_real_ticket_growth_in_history():
    chain = Chain(ticker="TST", name="Test", tier="core", group="home_specialty")
    fields = {
        "comp_sales_pct": {"value": -1.4, "status": "verified"},
        "comp_traffic_pct": {"value": -2.9, "status": "verified"},
        "comp_ticket_pct": {"value": 1.6, "status": "verified"},
        "ending_units": {"value": 282, "status": "verified"},
        "margin_pct": {"value": 43.7, "status": "verified"},
    }
    result = {"period_end": "2026-09-24", "fields": fields}
    q = build_history(chain, [result], {CORE_GOODS: _levels(150, 0.6)})["quarters"][0]
    assert q["cpi"]["cpi_yoy_pct"] == 0.6
    assert q["derived"]["real_ticket_growth_pct"] == 1.0

    q = build_history(chain, [result], None)["quarters"][0]
    assert q["derived"]["real_ticket_growth_pct"] is None
    assert q["not_computed"]["real_ticket_growth_pct"] == "CPI not loaded (run fetch-cpi)"

    q = build_history(chain, [result], {CORE_GOODS: {}})["quarters"][0]
    assert q["not_computed"]["real_ticket_growth_pct"] == "CPI not available for 2026-Q3"


def _fred(handler) -> FredHttp:
    fred = FredHttp(api_key="test-key")
    fred._client = httpx.Client(transport=httpx.MockTransport(handler))
    return fred


def test_fred_parses_observations_and_skips_dots():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["series_id"] == FOOD_AWAY
        return httpx.Response(200, json={"observations": [
            {"date": "2026-08-01", "value": "380.1"},
            {"date": "2026-09-01", "value": "."},
        ]})
    assert _fred(handler).monthly(FOOD_AWAY, "2022-01-01") == {"2026-08": 380.1}


def test_fred_error_does_not_leak_the_key():
    fred = _fred(lambda request: httpx.Response(400, json={}))
    with pytest.raises(RuntimeError) as exc:
        fred.monthly(FOOD_AWAY, "2022-01-01")
    assert "test-key" not in str(exc.value)


def test_fred_needs_a_key(monkeypatch):
    monkeypatch.delenv("FRED_API_KEY", raising=False)
    with pytest.raises(ConfigError):
        FredHttp()
