"""Universe test report (spec 3.1, 3.2, Phase 5 "done when").

For each chain, look at its last 4 extracted quarters and test the inclusion rule:

- Core rule: comp %, traffic % and ticket % (or price/mix %) each STATED as a number
  in every one of the 4 quarters. A ticket worked out as comp − traffic doesn't count,
  because the rule is about what the company reports.
- Watch rule: comp % stated as a number, and traffic or ticket direction stated
  (in words or numbers) in every one of the 4 quarters.

Verdicts: pass, pending review (a needed value is waiting on a review issue),
fail (a needed value is missing, rejected, or only derived), or not enough quarters.
This only reports; moving chains between core and watch list is a human decision.
"""

from __future__ import annotations

STATED = {"verified", "approved_manual"}
QUARTERS = 4

CORE_NEEDS = ["comp_sales_pct", "comp_traffic_pct", "comp_ticket_pct"]
WATCH_NEEDS = ["comp_sales_pct", ("traffic_direction", "ticket_direction")]

LABELS = {
    "comp_sales_pct": "comp", "comp_traffic_pct": "traffic", "comp_ticket_pct": "ticket",
    "traffic_direction": "traffic dir.", "ticket_direction": "ticket dir.",
}


def _cell(field: dict | None) -> str:
    """'ok', 'derived', 'flagged', 'rejected' or 'missing'."""
    if not field:
        return "missing"
    status = field.get("status", "missing")
    if status in STATED and field.get("value") is not None:
        return "ok"
    if status in {"derived", "flagged", "rejected"}:
        return status
    return "missing"


def _requirement_cells(needs: list, fields: dict) -> dict[str, str]:
    cells = {}
    for need in needs:
        if isinstance(need, tuple):  # any one of these is enough
            options = [_cell(fields.get(n)) for n in need]
            best = "ok" if "ok" in options else "flagged" if "flagged" in options else options[0]
            cells[" or ".join(LABELS[n] for n in need)] = best
        else:
            cells[LABELS[need]] = _cell(fields.get(need))
    return cells


def evaluate(chain, results: list[dict], is_q4: dict[str, bool] | None = None) -> dict:
    """Test one chain. `is_q4` = {period_end: True} for fiscal Q4s (10-K quarters), if known."""
    usable = sorted((r for r in results if "fields" in r and r.get("period_end")),
                    key=lambda r: r["period_end"])[-QUARTERS:]
    rule = "core" if chain.tier == "core" else "watch"
    needs = CORE_NEEDS if rule == "core" else WATCH_NEEDS
    rows = []
    for r in usable:
        cells = _requirement_cells(needs, r["fields"])
        rows.append({"period_end": r["period_end"], "is_q4": bool((is_q4 or {}).get(r["period_end"])),
                     "cells": cells,
                     "review_issues": sorted({f.get("review_issue") for f in r["fields"].values()
                                              if f.get("status") == "flagged" and f.get("review_issue")})})

    problems = [(row, name, cell) for row in rows for name, cell in row["cells"].items() if cell != "ok"]
    if len(rows) < QUARTERS:
        verdict = "not enough quarters"
    elif not problems:
        verdict = "pass"
    elif all(cell == "flagged" for _, _, cell in problems):
        verdict = "pending review"
    else:
        verdict = "fail"

    fails = [(row, name, cell) for row, name, cell in problems if cell != "flagged"]
    only_q4 = bool(fails) and all(row["is_q4"] for row, _, _ in fails)
    reasons = [f"{name} {cell} ({row['period_end']}{', fiscal Q4' if row['is_q4'] else ''})"
               for row, name, cell in problems]

    # A core chain that fails could still qualify for the watch list.
    watch_ok = None
    if rule == "core" and verdict == "fail":
        watch_ok = all(
            row["cells"].get("comp") == "ok"
            and (row["cells"].get("traffic") in {"ok"} or row["cells"].get("ticket") in {"ok"})
            for row in rows
        )
    return {
        "ticker": chain.ticker, "name": chain.name, "tier": chain.tier, "group": chain.group,
        "status_in_universe": getattr(chain, "status", None),
        "rule": rule, "verdict": verdict, "reasons": reasons, "fails_only_in_q4": only_q4,
        "would_pass_watch_rule": watch_ok, "quarters": rows,
    }


VERDICT_ORDER = {"fail": 0, "pending review": 1, "not enough quarters": 2, "pass": 3}
SYMBOL = {"ok": "✓", "derived": "derived", "flagged": "review", "rejected": "rejected", "missing": "–"}


def report_markdown(evaluations: list[dict]) -> str:
    counts: dict[str, int] = {}
    for e in evaluations:
        counts[f"{e['tier']} {e['verdict']}"] = counts.get(f"{e['tier']} {e['verdict']}", 0) + 1
    lines = ["# Universe test report", "",
             "Inclusion rules (spec 3.1, 3.2) tested on each chain's last 4 extracted quarters. "
             "Core: comp, traffic and ticket (or price/mix) stated as numbers every quarter; a ticket "
             "worked out as comp − traffic doesn't count. Watch list: comp as a number plus traffic or "
             "ticket direction every quarter. This report doesn't move any chain; that's a decision.", "",
             "**Totals:** " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())), "",
             "| Chain | Tier | Group | Verdict | Why | Note |", "|---|---|---|---|---|---|"]
    for e in sorted(evaluations, key=lambda e: (e["tier"] != "core", VERDICT_ORDER[e["verdict"]], e["ticker"])):
        note = []
        if e["fails_only_in_q4"]:
            note.append("fails only in fiscal Q4 (10-K quarter)")
        if e["would_pass_watch_rule"]:
            note.append("would pass the watch-list rule")
        if e["status_in_universe"] == "to_confirm":
            note.append("○ to confirm")
        why = "; ".join(e["reasons"][:4]) + (f"; +{len(e['reasons']) - 4} more" if len(e["reasons"]) > 4 else "")
        lines.append(f"| {e['ticker']} | {e['tier']} | {e['group']} | **{e['verdict']}** | {why} | {'; '.join(note)} |")
    lines += ["", "## Quarter by quarter", ""]
    for e in sorted(evaluations, key=lambda e: (e["tier"] != "core", e["ticker"])):
        if not e["quarters"]:
            continue
        names = list(e["quarters"][0]["cells"])
        lines += [f"**{e['ticker']}** ({e['verdict']})", "",
                  "| Period end | " + " | ".join(names) + " | Review issues |",
                  "|---|" + "---|" * len(names) + "---|"]
        for row in e["quarters"]:
            pe = row["period_end"] + (" (Q4)" if row["is_q4"] else "")
            cells = " | ".join(SYMBOL[row["cells"][n]] for n in names)
            issues = ", ".join(f"#{i}" for i in row["review_issues"])
            lines.append(f"| {pe} | {cells} | {issues} |")
        lines.append("")
    return "\n".join(lines)
