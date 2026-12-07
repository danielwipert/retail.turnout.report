"""Badges and tags (spec 7.1, 7.2). First match wins, worst news first.

Null rule: if any input a rule needs is null, that rule can't match.
"""

from __future__ import annotations

STABLE = "Stable / Transitional"

# (badge, short name for "also:" tags, inputs it needs, test)
RULES = [
    ("Structural Distress", "Structural Distress",
     ("traffic", "margin_yoy_bps"),
     lambda v: v["traffic"] < -2.0 and v["margin_yoy_bps"] < -50),
    ("Price-Masking Warning", "Price-Masking",
     ("comp", "traffic", "spread"),
     lambda v: v["comp"] > 0 and v["traffic"] < -1.0 and v["spread"] > 3.0),
    ("True Compounder", "True Compounder",
     ("traffic", "real_ticket", "margin_yoy_bps"),
     lambda v: v["traffic"] > 1.5 and v["real_ticket"] > 0.0 and v["margin_yoy_bps"] >= 0),
    ("Traffic Share Stealer", "Traffic Share Stealer",
     ("traffic", "real_ticket"),
     lambda v: v["traffic"] > 1.5 and v["real_ticket"] <= 0.0),
]


def classify(quarter: dict) -> dict:
    """Return {"badge", "tags", "matched", "inputs"} for one quarter record."""
    m, d = quarter["metrics"], quarter["derived"]
    v = {
        "comp": m["comp_sales_pct"],
        "traffic": m["comp_traffic_pct"],
        "spread": d["price_masking_spread"],
        "real_ticket": d["real_ticket_growth_pct"],
        "margin_yoy_bps": d["margin_yoy_bps"],
        "net_unit_growth": d["net_unit_growth_pct"],
    }
    matched = [(badge, short) for badge, short, needs, test in RULES
               if all(v[n] is not None for n in needs) and test(v)]

    badge = matched[0][0] if matched else STABLE
    tags = [f"also: {short}" for _, short in matched[1:]]
    if v["traffic"] is None:
        tags.append("Insufficient data")
    if v["net_unit_growth"] is not None and v["traffic"] is not None \
            and v["net_unit_growth"] > 6.0 and v["traffic"] < -1.5:
        tags.append("Cannibalization Alert")
    if m.get("ticket_is_derived"):
        tags.append("Derived Ticket")
    return {"badge": badge, "tags": tags, "matched": [b for b, _ in matched], "inputs": v}


def apply_badges(histories: list[dict]) -> None:
    """Badge every quarter of every core chain (in place). Watch-list chains get none."""
    for h in histories:
        for q in h["quarters"]:
            if h.get("tier") != "core":
                q["derived"]["badge"], q["derived"]["tags"] = None, []
                continue
            result = classify(q)
            q["derived"]["badge"] = result["badge"]
            q["derived"]["tags"] = result["tags"]
