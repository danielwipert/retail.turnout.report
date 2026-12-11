"""Peer comparison (spec 4.2): how a chain's comp sales compare with its group.

peer_share_delta_pct = comp_sales_pct - median(comp_sales_pct of the OTHER core chains
in the same group, same calendar quarter). Fewer than 3 peers with data -> null.
"""

from __future__ import annotations

from statistics import median

MIN_PEERS = 3


def _comp_by_group(histories: list[dict], calendar_quarter: str) -> dict[str, dict[str, float]]:
    """{group: {ticker: comp_sales_pct}} for core chains with a comp number that quarter."""
    out: dict[str, dict[str, float]] = {}
    for h in histories:
        if h.get("tier") != "core":
            continue
        for q in h["quarters"]:
            if q["calendar_quarter"] == calendar_quarter and q["metrics"]["comp_sales_pct"] is not None \
                    and "calendar_collision" not in q["flags"]:
                out.setdefault(h["group"], {})[h["ticker"]] = q["metrics"]["comp_sales_pct"]
    return out


def group_medians(histories: list[dict], calendar_quarter: str) -> dict[str, dict]:
    """Median comp of all core chains in each group (display only; includes every chain)."""
    return {
        group: {"comp_sales_pct": round(median(comps.values()), 1), "n": len(comps)}
        for group, comps in sorted(_comp_by_group(histories, calendar_quarter).items())
    }


def apply_peer_deltas(histories: list[dict]) -> None:
    """Fill derived.peer_share_delta_pct on every quarter of every history (in place)."""
    labels = {q["calendar_quarter"] for h in histories for q in h["quarters"]}
    by_label = {label: _comp_by_group(histories, label) for label in labels}
    for h in histories:
        if h.get("tier") != "core":
            continue  # watch list: no peer comparison (spec 3.2)
        for q in h["quarters"]:
            q["derived"]["peer_share_delta_pct"] = None
            q.pop("peers", None)
            comp = q["metrics"]["comp_sales_pct"]
            peers = {t: v for t, v in by_label[q["calendar_quarter"]].get(h["group"], {}).items()
                     if t != h["ticker"]}
            if h.get("tier") != "core":
                reason = "watch-list chain (no peer comparison)"
            elif comp is None:
                reason = "comp sales missing"
            elif len(peers) < MIN_PEERS:
                reason = f"only {len(peers)} peer(s) with data in {h['group']} (need {MIN_PEERS})"
            else:
                peer_median = median(peers.values())
                q["derived"]["peer_share_delta_pct"] = round(comp - peer_median, 1)
                q["peers"] = {"median_comp_sales_pct": round(peer_median, 2), "tickers": sorted(peers)}
                q["not_computed"].pop("peer_share_delta_pct", None)
                continue
            q["not_computed"]["peer_share_delta_pct"] = reason
            q["not_computed"] = dict(sorted(q["not_computed"].items()))
