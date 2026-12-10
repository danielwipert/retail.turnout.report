"""Model bake-off (decision P2-2): run several models on the same quarters and compare.

"False pass" = a verified value that's probably wrong. Where our current data
(data/extracted: verified, derived or human-approved values) has the field, that is
the reference. Otherwise it's estimated by agreement: when at least two models verify
the same field and agree, a model that verified a *different* value is suspect.
"""

from __future__ import annotations

from collections import Counter, defaultdict

PASS_STATUSES = {"verified"}


def compare(results: dict[str, list[dict]], reference: dict[tuple, object] | None = None) -> dict:
    """results = {model: [quarter result, ...]} → per-model stats and disagreements.

    reference = {(ticker, period_end, field): value} from our current data (optional).
    """
    reference = reference or {}
    stats = {}
    verified_values: dict[tuple, dict[str, object]] = defaultdict(dict)
    for model, quarters in results.items():
        s = {"verified": 0, "flagged": 0, "missing": 0, "derived": 0, "fields": 0,
             "cost_usd": 0.0, "prompt_tokens": 0, "calls": 0, "errors": 0, "suspected_false_pass": 0}
        for q in quarters:
            if "error" in q:
                s["errors"] += 1
                continue
            s["cost_usd"] += q["usage"]["cost_usd"]
            s["prompt_tokens"] += q["usage"]["prompt_tokens"]
            s["calls"] += q["usage"]["calls"]
            for name, r in q["fields"].items():
                s["fields"] += 1
                s[r["status"]] = s.get(r["status"], 0) + 1
                if r["status"] in PASS_STATUSES:
                    verified_values[(q["ticker"], q["period_end"], name)][model] = round(float(r["value"]), 2) \
                        if not isinstance(r["value"], str) else r["value"]
        stats[model] = s

    disagreements = []
    for key, by_model in verified_values.items():
        counts = Counter(by_model.values())
        if key in reference:
            majority = reference[key]
            if all(v == majority for v in by_model.values()):
                continue
            disagreements.append({"key": key, "values": by_model, "majority": majority, "basis": "current data"})
        else:
            if len(counts) < 2:
                continue
            top_value, top_n = counts.most_common(1)[0]
            majority = top_value if top_n >= 2 else None
            disagreements.append({"key": key, "values": by_model, "majority": majority, "basis": "models"})
        if majority is not None:
            for model, v in by_model.items():
                if v != majority:
                    stats[model]["suspected_false_pass"] += 1
    return {"stats": stats, "disagreements": disagreements}


def recommend(stats: dict, usable: set[str] | None = None) -> str | None:
    """Cheapest model with zero suspected false passes, no errors, and ≥90% of the best verified count.

    `usable` = models OpenRouter offers now (None = don't check). Retired models still count
    as voices in the agreement check, but can't be recommended.
    """
    if not stats:
        return None
    best = max(s["verified"] for s in stats.values())
    ok = [m for m, s in stats.items()
          if s["suspected_false_pass"] == 0 and s["errors"] == 0 and s["verified"] >= 0.9 * best
          and (usable is None or m in usable)]
    if not ok:
        return None
    return min(ok, key=lambda m: stats[m]["cost_usd"])


def _availability(model: str, usable: set[str] | None) -> str:
    if usable is None:
        return "?"
    return "yes" if model in usable else "**no**"


def report_markdown(comparison: dict, quarters_per_model: int, usable: set[str] | None = None) -> str:
    stats = comparison["stats"]
    lines = [
        "## Model bake-off",
        "",
        f"Quarters per model: {quarters_per_model}",
        "",
        "| Model | On OpenRouter now | Verified | Flagged | Missing | Derived | Suspected false passes | Errors "
        "| Cost (USD) | Input tokens |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for model, s in sorted(stats.items(), key=lambda kv: kv[1]["cost_usd"]):
        if s["fields"] == 0 and s["errors"] == 0:
            lines.append(f"| `{model}` | {_availability(model, usable)} | no results (its job failed: see its log) "
                         "| | | | | | | |")
            continue
        lines.append(
            f"| `{model}` | {_availability(model, usable)} | {s['verified']} | {s['flagged']} | {s['missing']} | {s['derived']} | "
            f"{s['suspected_false_pass']} | {s['errors']} | ${s['cost_usd']:.4f} | {s['prompt_tokens']:,} |"
        )
    pick = recommend(stats, usable)
    lines += ["", f"**Recommended:** `{pick}`" if pick else "**Recommended:** none passed. Look at the disagreements below.", ""]
    if usable is not None and any(m not in usable for m in stats):
        lines += ["Models marked **no** are retired or no longer support structured output. Their saved "
                  "answers still count in the agreement check, but they can't be recommended.", ""]
    if comparison["disagreements"]:
        lines += ["### Disagreements (verified values that differ between models)", "",
                  "| Chain | Quarter | Field | Values | Reference | From |", "|---|---|---|---|---|---|"]
        for d in sorted(comparison["disagreements"], key=lambda d: d["key"]):
            t, p, f = d["key"]
            vals = ", ".join(f"{m.split('/')[-1]}={v}" for m, v in d["values"].items())
            lines.append(f"| {t} | {p} | {f} | {vals} | {d['majority']} | {d.get('basis', 'models')} |")
    return "\n".join(lines) + "\n"
