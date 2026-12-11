"""Command line: `python -m turnout <command>`.

Commands
  resolve-ciks   Look up each chain's SEC CIK number and save it to data/universe.json
  fetch          Download and cache filings (default: the 3 Phase 1 test chains)
  status         Show what's cached and any quarters that need a human look
  fetch-cpi      Download CPI series from FRED -> data/macro/cpi.json
  fetch-xbrl     Download SEC XBRL company facts (trimmed) -> data/xbrl/{TICKER}.json
  compute        Signals, peers, badges -> data/history/{TICKER}.json, data/quarters/{YYYY-Qn}.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from turnout import cache, filings
from turnout.config import DATA_DIR, RAW_DIR, ConfigError, sec_user_agent
from turnout.sources.sec import SecHttpFetcher
from turnout.universe import load_universe, resolve_ciks, save_universe, select

PHASE1_TEST_CHAINS = ["TXRH", "WMT", "FND"]


def _fetcher() -> SecHttpFetcher:
    return SecHttpFetcher(sec_user_agent())


def cmd_resolve_ciks(args: argparse.Namespace) -> int:
    chains = load_universe()
    missing = resolve_ciks(chains, _fetcher())
    save_universe(chains)
    print(f"CIKs saved for {len(chains) - len(missing)} of {len(chains)} chains.")
    if missing:
        print("Not found in SEC ticker list (check the ticker):", ", ".join(missing))
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    chains = load_universe()
    fetcher = _fetcher()
    if any(c.cik is None for c in chains):
        resolve_ciks(chains, fetcher)
        save_universe(chains)

    tickers = None if args.all else (args.tickers or PHASE1_TEST_CHAINS)
    targets = select(chains, tickers)

    problems = 0
    for chain in targets:
        if not chain.cik:
            print(f"{chain.ticker}: no CIK, skipping")
            problems += 1
            continue
        print(f"\n{chain.ticker}  ({chain.name}, CIK {chain.cik})")
        try:
            quarters = filings.discover(chain.cik, fetcher, n_quarters=args.quarters)
        except Exception as exc:  # keep going with the other chains
            print(f"  ERROR finding filings: {exc}")
            problems += 1
            continue
        for quarter in quarters:
            label = f"  {quarter.period_end}  {quarter.periodic.form:<5}"
            if not args.force and cache.is_cached(chain.ticker, quarter):
                print(f"{label}  cached")
                continue
            try:
                manifest = cache.fetch_quarter(chain.ticker, chain.cik, quarter, fetcher)
            except Exception as exc:
                print(f"{label}  ERROR: {exc}")
                problems += 1
                continue
            ex = manifest["earnings_8k"]
            release = f"8-K {ex['filing_date']} ({len(manifest['exhibits'])} ex-99)" if ex else "no 8-K"
            flags = f"  ! {', '.join(manifest['flags'])}" if manifest["flags"] else ""
            print(f"{label}  saved  {release}{flags}")
    print(f"\nDone. Files are in {RAW_DIR}")
    return 1 if problems else 0


def cmd_status(args: argparse.Namespace) -> int:
    if not RAW_DIR.exists():
        print("Nothing cached yet. Run: python -m turnout fetch")
        return 0
    for ticker_dir in sorted(p for p in RAW_DIR.iterdir() if p.is_dir()):
        print(ticker_dir.name)
        for qdir in sorted((p for p in ticker_dir.iterdir() if p.is_dir()), reverse=True):
            mpath = qdir / cache.MANIFEST
            if not mpath.exists():
                print(f"  {qdir.name}  incomplete")
                continue
            m = json.loads(mpath.read_text())
            flags = f"  ! {', '.join(m['flags'])}" if m.get("flags") else ""
            print(f"  {qdir.name}  {m['periodic']['form']:<5}  ex-99: {len(m['exhibits'])}{flags}")
            if m.get("earnings_8k"):
                e = m["earnings_8k"]
                print(f"      8-K {e['filing_date']} score {e.get('score')}: {e.get('headline', '')}")
    return 0


def _settings() -> dict:
    return json.loads((DATA_DIR / "settings.json").read_text())


def cmd_storage(args: argparse.Namespace) -> int:
    from turnout import storage

    store = storage.R2Store()
    if args.action == "pull":
        n = storage.pull(store, args.tickers)
        print(f"Downloaded {n} files from R2.")
    else:
        n = storage.push(store)
        print(f"Uploaded {n} new or changed files to R2.")
    return 0


def _targets(args: argparse.Namespace) -> list:
    chains = load_universe()
    tickers = None if args.all else (args.tickers or PHASE1_TEST_CHAINS)
    return select(chains, tickers)


def _run_model(model: str, targets: list, out_dir: Path | None, force: bool,
               max_quarters: int | None = None, fallback: str | None = None) -> list[dict]:
    """Extract every quarter of every target chain with `model`.

    A saved answer from `model` (or from `fallback`) is reused and re-checked, so only
    new quarters cost anything. If `model` fails a quarter after its retries, `fallback`
    gets one try at it.
    """
    from turnout.extract.llm import OpenRouterExtractor
    from turnout.extract.run import extract_quarter, quarter_dirs, result_path, reverify

    extractor = OpenRouterExtractor(model)
    backup = OpenRouterExtractor(fallback) if fallback and fallback != model else None
    reusable = {model} | ({fallback} if backup else set())
    results = []
    for chain in targets:
        for qdir in quarter_dirs(chain.ticker)[:max_quarters]:
            print(f"  {chain.ticker} {qdir.name} ...", flush=True)
            path = result_path(chain.ticker, qdir.name, out_dir) if out_dir else result_path(chain.ticker, qdir.name)
            if not force and path.exists() and json.loads(path.read_text()).get("model") in reusable:
                saved = reverify(json.loads(path.read_text()), chain, qdir)
                path.write_text(json.dumps(saved, indent=2) + "\n")
                results.append(saved)
                print(f"  {chain.ticker} {qdir.name}  reused saved answer (re-checked)")
                continue
            try:
                result = extract_quarter(chain, qdir, extractor)
            except Exception as exc:  # keep going
                if backup is None:
                    print(f"  {chain.ticker} {qdir.name}  ERROR: {exc}")
                    results.append({"ticker": chain.ticker, "period_end": qdir.name, "error": str(exc)})
                    continue
                print(f"  {chain.ticker} {qdir.name}  {model} failed ({str(exc)[:120]}); trying {fallback}")
                try:
                    result = extract_quarter(chain, qdir, backup)
                except Exception as exc2:
                    print(f"  {chain.ticker} {qdir.name}  ERROR: both models failed: {exc2}")
                    results.append({"ticker": chain.ticker, "period_end": qdir.name, "error": str(exc2)})
                    continue
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result, indent=2) + "\n")
            counts = {}
            for r in result["fields"].values():
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
            print(f"  {chain.ticker} {qdir.name}  {summary}  ${result['usage']['cost_usd']:.4f}")
            results.append(result)
    return results


MAX_FAILED_SHARE = 0.10


def cmd_extract(args: argparse.Namespace) -> int:
    model = args.model or _settings().get("extraction_model")
    if not model:
        print("No extraction model set. Run the model bake-off, then put the winner in "
              "data/settings.json (extraction_model), or pass --model.")
        return 2
    from turnout.extract.run import check_series, result_path

    fallback = None if args.model else _settings().get("fallback_model")
    print(f"Extracting with {model}" + (f" (fallback: {fallback})" if fallback else ""))
    results = _run_model(model, _targets(args), None, args.force, args.quarters, fallback)
    by_ticker: dict[str, list[dict]] = {}
    for r in results:
        by_ticker.setdefault(r["ticker"], []).append(r)
    for ticker, rs in by_ticker.items():
        n = check_series(rs)
        if n:
            print(f"  {ticker}: {n} value(s) out of line with neighbouring quarters -> flagged for review")
        for r in rs:
            if "fields" in r:
                result_path(ticker, r["period_end"]).write_text(json.dumps(r, indent=2) + "\n")
    failed = [r for r in results if "error" in r]
    if failed:
        print(f"\n{len(failed)} of {len(results)} quarters failed; they'll be tried again on the next run: "
              + ", ".join(f"{r['ticker']} {r['period_end']}" for r in failed))
    # Red only when something is really wrong (e.g. a retired model), not for a few stragglers.
    return 1 if results and len(failed) > MAX_FAILED_SHARE * len(results) else 0


def cmd_bakeoff(args: argparse.Namespace) -> int:
    from turnout.extract import bakeoff

    from turnout.extract.llm import openrouter_usable_models

    models = args.models or _settings()["bakeoff_models"]
    usable = openrouter_usable_models()
    missing = [m for m in models if m not in usable]
    if missing:
        print("Not available on OpenRouter with structured output (retired, misspelled, or no JSON schema "
              f"support): {', '.join(missing)}")
        return 1
    targets = _targets(args)
    all_results = {}
    for model in models:
        print(f"\n=== {model} ===")
        out = DATA_DIR / "bakeoff" / model.replace("/", "__")
        all_results[model] = _run_model(model, targets, out, args.force, args.quarters)
    n = max((len(v) for v in all_results.values()), default=0)
    report = bakeoff.report_markdown(bakeoff.compare(all_results, _reference_values()), n)
    (DATA_DIR / "bakeoff").mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "bakeoff" / "report.md").write_text(report)
    print("\n" + report)
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    from turnout import review

    tracker = review.GitHubIssues()
    if args.action == "open":
        print(f"Closed {review.close_stale(tracker)} review issues that no longer apply.")
        print(f"Opened {review.open_issues(tracker)} review issues.")
        return 0
    event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
    issue, comment = event["issue"], event["comment"]
    msg = review.apply_comment(issue.get("body", ""), comment.get("body", ""),
                               comment.get("html_url", ""), comment["user"]["login"])
    if msg is None:
        print("No review command in this comment.")
        return 0
    print(msg)
    Path("review_message.txt").write_text(msg)
    return 0


def _reference_values() -> dict[tuple, object]:
    """Current data as the bake-off's reference: verified, derived or human-approved values."""
    ref = {}
    for path in (DATA_DIR / "extracted").glob("*/*.json"):
        d = json.loads(path.read_text())
        for name, f in d.get("fields", {}).items():
            if f.get("status") in {"verified", "derived", "approved_manual"} and f.get("value") is not None:
                v = f["value"]
                ref[(d["ticker"], d["period_end"], name)] = round(float(v), 2) if not isinstance(v, str) else v
    return ref


def cmd_bakeoff_report(args: argparse.Namespace) -> int:
    """Compare the CURRENT candidates (data/settings.json bakeoff_models) against our current data.

    Older model folders in data/bakeoff/ are kept for the record but not counted: their answers
    may predate prompt fixes and would outvote correct new answers.
    """
    from turnout.extract import bakeoff
    from turnout.extract.llm import openrouter_usable_models

    base = DATA_DIR / "bakeoff"
    candidates = getattr(args, "models", None) or _settings()["bakeoff_models"]
    all_results = {}
    for model in candidates:
        model_dir = base / model.replace("/", "__")
        all_results[model] = [json.loads(p.read_text()) for p in sorted(model_dir.glob("*/*.json"))] \
            if model_dir.exists() else []
    try:
        usable = openrouter_usable_models()
    except Exception as exc:  # report still useful without it
        print(f"Couldn't check OpenRouter's model list ({exc}); availability shown as '?'.")
        usable = None
    n = max((len(v) for v in all_results.values()), default=0)
    report = bakeoff.report_markdown(bakeoff.compare(all_results, _reference_values()), n, usable)
    (base / "report.md").write_text(report)
    print(report)
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    """Print the lines of a saved filing that match a pattern, with context."""
    import re as _re

    qdir = RAW_DIR / args.ticker.upper() / args.period
    if not qdir.exists():
        print(f"Not saved: {qdir}")
        return 1
    pattern = _re.compile(args.pattern, _re.I)
    for path in sorted(qdir.glob("*.txt")):
        lines = path.read_text(encoding="utf-8").splitlines()
        hits = [i for i, line in enumerate(lines) if pattern.search(line)]
        print(f"\n===== {path.name}: {len(hits)} matching lines =====")
        shown = set()
        for i in hits[: args.max]:
            for j in range(max(0, i - args.context), min(len(lines), i + args.context + 1)):
                if j not in shown:
                    print(f"{j:6d}{'>' if j == i else ' '} {lines[j]!r}")
                    shown.add(j)
            print("   ...")
    return 0


def _fmt(value, suffix: str = "") -> str:
    return "–" if value is None else f"{value:+g}{suffix}" if suffix else f"{value:g}"


CPI_PATH = DATA_DIR / "macro" / "cpi.json"
CPI_START = "2022-01-01"  # enough for YoY on every backfilled quarter


def cmd_fetch_cpi(args: argparse.Namespace) -> int:
    from turnout.compute.cpi import SERIES
    from turnout.sources.fred import FredHttp

    fred = FredHttp()
    out = {"_about": "Monthly CPI-U index levels (not seasonally adjusted) from FRED. "
                     "Used for real_ticket_growth_pct (spec 6.1). Rebuilt by `fetch-cpi`.",
           "series": {}}
    for series_id, title in SERIES.items():
        monthly = fred.monthly(series_id, CPI_START)
        if not monthly:
            print(f"{series_id}: FRED returned no data")
            return 1
        out["series"][series_id] = {"title": title, "latest_month": max(monthly), "monthly": monthly}
        print(f"{series_id}  {title}: {len(monthly)} months, latest {max(monthly)}")
    CPI_PATH.parent.mkdir(parents=True, exist_ok=True)
    CPI_PATH.write_text(json.dumps(out, indent=2) + "\n")
    return 0


XBRL_DIR = DATA_DIR / "xbrl"
XBRL_OVERRIDES = DATA_DIR / "xbrl_overrides.json"


def _xbrl_overrides() -> dict:
    if not XBRL_OVERRIDES.exists():
        return {}
    return {k: v for k, v in json.loads(XBRL_OVERRIDES.read_text()).items() if not k.startswith("_")}


def cmd_fetch_xbrl(args: argparse.Namespace) -> int:
    """Phase 4: SEC company facts for every chain we have extracted data for (or --tickers)."""
    from turnout.sources.xbrl import fetch_companyfacts, trim

    chains = {c.ticker: c for c in load_universe()}
    extracted = DATA_DIR / "extracted"
    have = sorted(p.name for p in extracted.iterdir() if p.is_dir()) if extracted.exists() else []
    tickers = [t.upper() for t in args.tickers] if args.tickers else have
    fetcher = SecHttpFetcher(sec_user_agent())
    overrides = _xbrl_overrides()
    XBRL_DIR.mkdir(parents=True, exist_ok=True)
    failed = 0
    for ticker in tickers:
        chain = chains.get(ticker)
        if not chain or not chain.cik:
            print(f"{ticker}: no CIK in data/universe.json, skipping")
            failed += 1
            continue
        try:
            trimmed = trim(fetch_companyfacts(fetcher, chain.cik), overrides.get(ticker))
        except Exception as exc:
            print(f"{ticker}: couldn't fetch company facts ({exc})")
            failed += 1
            continue
        (XBRL_DIR / f"{ticker}.json").write_text(json.dumps(trimmed, indent=1) + "\n")
        counts = ", ".join(f"{t} {len(r)}" for t, r in trimmed["facts"].items())
        print(f"{ticker}: {counts}")
    return 1 if failed else 0


def _load_cpi() -> dict | None:
    if not CPI_PATH.exists():
        return None
    return {sid: s["monthly"] for sid, s in json.loads(CPI_PATH.read_text())["series"].items()}


QUARTERS_DIR = DATA_DIR / "quarters"


def _write_quarter(quarter: dict) -> bool:
    """Write data/quarters/{label}.json. Returns True if it changed.

    generated_at only moves when the content does, so a re-run with nothing new commits nothing.
    """
    path = QUARTERS_DIR / f"{quarter['calendar_quarter']}.json"
    if path.exists():
        old = json.loads(path.read_text())
        old_stamp = old.pop("generated_at", None)
        if old == quarter:
            return False
    stamped = {"calendar_quarter": quarter["calendar_quarter"],
               "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               **quarter}
    path.write_text(json.dumps(stamped, indent=2) + "\n")
    return True


def cmd_compute(args: argparse.Namespace) -> int:
    """Phase 3: calendar mapping, derived signals, peers, badges, quarter files. No network."""
    from turnout.compute.badges import apply_badges
    from turnout.compute.derive import build_history
    from turnout.compute.peers import apply_peer_deltas
    from turnout.publish.build_json import build_quarter

    extracted = DATA_DIR / "extracted"
    have = sorted(p.name for p in extracted.iterdir() if p.is_dir()) if extracted.exists() else []
    chains = {c.ticker: c for c in load_universe()}
    cpi = _load_cpi()

    # 1. One history per chain (calendar labels + per-chain signals)
    histories = []
    results_by_ticker: dict[str, list[dict]] = {}
    for ticker in have:
        if ticker not in chains:
            print(f"{ticker}: not in data/universe.json, skipping")
            continue
        results = [json.loads(p.read_text()) for p in sorted((extracted / ticker).glob("*.json"))]
        results_by_ticker[ticker] = results
        if results:
            histories.append(build_history(chains[ticker], results, cpi))

    # 1b. Company Health from XBRL (spec 7A), matched to each quarter by period end
    from turnout.compute.health import build_health, match_period

    overrides = _xbrl_overrides()
    for h in histories:
        path = XBRL_DIR / f"{h['ticker']}.json"
        health = build_health(h["group"], json.loads(path.read_text()), overrides.get(h["ticker"])) \
            if path.exists() else {}
        for q in h["quarters"]:
            block = match_period(health, q["period_end_date"]) if health else None
            q["fiscal_period"] = block["fiscal_period"] if block else None
            q["health"] = block
            if block is None:
                q["not_computed"]["health"] = ("no XBRL facts saved yet (run fetch-xbrl)" if not health
                                               else "no 10-Q/10-K in XBRL with this period end")
            else:
                q["not_computed"].pop("health", None)
            q["not_computed"] = dict(sorted(q["not_computed"].items()))

    # 2. Signals that need every chain at once, then badges
    apply_peer_deltas(histories)
    apply_badges(histories)

    history_dir = DATA_DIR / "history"
    history_dir.mkdir(parents=True, exist_ok=True)
    for h in histories:
        (history_dir / f"{h['ticker']}.json").write_text(json.dumps(h, indent=2) + "\n")

    # 3. One file per calendar quarter (spec 8.1)
    QUARTERS_DIR.mkdir(parents=True, exist_ok=True)
    labels = sorted({q["calendar_quarter"] for h in histories for q in h["quarters"]})
    changed = [label for label in labels if _write_quarter(build_quarter(histories, label, cpi))]

    # 4. Universe test report (spec 3.1/3.2): every chain in the universe, with or without data
    from turnout.compute import universe_report

    q4_by_ticker = {h["ticker"]: {q["period_end_date"]: (q.get("fiscal_period") or "").endswith("Q4")
                                  for q in h["quarters"]} for h in histories}
    evaluations = [universe_report.evaluate(c, results_by_ticker.get(t, []), q4_by_ticker.get(t))
                   for t, c in chains.items()]
    (DATA_DIR / "universe_report.md").write_text(universe_report.report_markdown(evaluations) + "\n")
    tally: dict[str, int] = {}
    for e in evaluations:
        tally[f"{e['tier']} {e['verdict']}"] = tally.get(f"{e['tier']} {e['verdict']}", 0) + 1

    # 5. Run summary
    lines = ["## Derived signals", ""]
    lines += ["**Universe test** (`data/universe_report.md`): "
              + ", ".join(f"{k}: {v}" for k, v in sorted(tally.items())), ""]
    if cpi is None:
        lines += ["CPI not loaded yet, so real ticket growth is blank. Add the FRED_API_KEY secret.", ""]
    lines += [f"Quarter files: {len(labels)} built, {len(changed)} changed"
              + (f" ({', '.join(changed)})" if changed else "") + ".", ""]
    for history in [h for h in histories if h.get("tier") == "core"]:
        lines += [f"### {history['ticker']} ({history['company_name']})", "",
                  "| Calendar qtr | Period end | Comp | Traffic | Ticket | Stores | Store growth "
                  "| Margin | Margin YoY | Price-masking spread | CPI | Real ticket | Vs peers "
                  "| Badge | Tags | Fiscal | Rev growth | Op margin YoY | FCF margin TTM | Inv vs sales "
                  "| Interest cover | Health | Notes |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for q in reversed(history["quarters"]):
            m, d = q["metrics"], q["derived"]
            notes = q["flags"] + q["notes"] + [
                f"{k} not used ({v['status']})" for k, v in q["excluded_inputs"].items()]
            margin_yoy = "–" if d["margin_yoy_bps"] is None else f"{d['margin_yoy_bps']:+d} bps"
            hb = q.get("health") or {}
            if hb:
                notes += hb["flags"]
            cover = hb.get("interest_coverage_ttm")
            cover = "–" if cover is None else cover if isinstance(cover, str) else f"{cover:g}x"
            opm = hb.get("op_margin_yoy_bps")
            health_cells = (
                f"| {q.get('fiscal_period') or '–'} | {_fmt(hb.get('revenue_growth_pct'), '%')} "
                f"| {'–' if opm is None else f'{opm:+d} bps'} | {_fmt(hb.get('fcf_margin_ttm_pct'), '%')} "
                f"| {_fmt(hb.get('inventory_sales_spread_pct'))} | {cover} "
                f"| {hb.get('grade', '–')}{(': ' + '; '.join(hb['triggers'])) if hb.get('triggers') else ''} ")
            lines.append(
                f"| {q['calendar_quarter']} | {q['period_end_date']} | {_fmt(m['comp_sales_pct'], '%')} "
                f"| {_fmt(m['comp_traffic_pct'], '%')} | {_fmt(m['comp_ticket_pct'], '%')} "
                f"| {_fmt(m['ending_units'])} | {_fmt(d['net_unit_growth_pct'], '%')} "
                f"| {_fmt(m['margin_pct'])}% | {margin_yoy} | {_fmt(d['price_masking_spread'])} "
                f"| {_fmt(q['cpi']['cpi_yoy_pct'] if q['cpi'] else None, '%')} "
                f"| {_fmt(d['real_ticket_growth_pct'], '%')} | {_fmt(d['peer_share_delta_pct'], '%')} "
                f"| {d['badge'] or '–'} | {', '.join(d['tags'])} "
                + health_cells +
                f"| {'; '.join(notes)} |".replace("| –% |", "| – |"))
        lines.append("")
    for history in [h for h in histories if h.get("tier") != "core"]:
        lines += [f"### {history['ticker']} ({history['company_name']}), watch list", "",
                  "| Calendar qtr | Period end | Fiscal | Comp | Traffic | Ticket | Rev growth "
                  "| FCF margin TTM | Health | Notes |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for q in reversed(history["quarters"]):
            m, hb = q["metrics"], q.get("health") or {}
            notes = q["flags"] + [f"{k} not used ({v['status']})" for k, v in q["excluded_inputs"].items()] \
                + hb.get("flags", [])
            lines.append(
                f"| {q['calendar_quarter']} | {q['period_end_date']} | {q.get('fiscal_period') or '–'} "
                f"| {_fmt(m['comp_sales_pct'], '%')} | {m['traffic_direction'] or '–'} "
                f"| {m['ticket_direction'] or '–'} | {_fmt(hb.get('revenue_growth_pct'), '%')} "
                f"| {_fmt(hb.get('fcf_margin_ttm_pct'), '%')} "
                f"| {hb.get('grade', '–')}{(': ' + '; '.join(hb['triggers'])) if hb.get('triggers') else ''} "
                f"| {'; '.join(notes)} |")
        lines.append("")
    lines.append("`–` = not computed (an input is missing, flagged, or there's no year-ago quarter yet).")
    print("\n".join(lines))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m turnout", description="The Turnout Report pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("resolve-ciks", help="Look up CIK numbers").set_defaults(func=cmd_resolve_ciks)

    fetch = sub.add_parser("fetch", help="Download and cache filings")
    fetch.add_argument("--tickers", nargs="+", help="Tickers to fetch (default: TXRH WMT FND)")
    fetch.add_argument("--all", action="store_true", help="Fetch every chain in the universe")
    fetch.add_argument("--quarters", type=int, default=8, help="How many quarters back (default 8)")
    fetch.add_argument("--force", action="store_true", help="Re-download even if cached")
    fetch.set_defaults(func=cmd_fetch)

    sub.add_parser("status", help="Show cached filings").set_defaults(func=cmd_status)

    sub.add_parser("fetch-cpi", help="Download CPI series from FRED").set_defaults(func=cmd_fetch_cpi)

    fx = sub.add_parser("fetch-xbrl", help="Download SEC XBRL company facts (trimmed)")
    fx.add_argument("--tickers", nargs="+", help="Tickers (default: every chain with extracted data)")
    fx.set_defaults(func=cmd_fetch_xbrl)

    comp = sub.add_parser("compute", help="Signals, peers, badges and quarter files (no network)")
    comp.set_defaults(func=cmd_compute)

    st = sub.add_parser("storage", help="Sync data/raw with Cloudflare R2")
    st.add_argument("action", choices=["pull", "push"])
    st.add_argument("--tickers", nargs="+", help="Only these tickers (pull only)")
    st.set_defaults(func=cmd_storage)

    for name, func, help_text in [
        ("extract", cmd_extract, "Extract numbers with the chosen model"),
        ("bakeoff", cmd_bakeoff, "Compare several models on the same quarters"),
    ]:
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--tickers", nargs="+", help="Tickers (default: TXRH WMT FND)")
        p.add_argument("--all", action="store_true", help="Every chain")
        p.add_argument("--force", action="store_true", help="Redo even if already extracted")
        p.add_argument("--quarters", type=int, default=None, help="Only the latest N quarters per chain (quick tests)")
        if name == "extract":
            p.add_argument("--model", help="OpenRouter model id (default: data/settings.json)")
        else:
            p.add_argument("--models", nargs="+", help="Model ids (default: data/settings.json)")
        p.set_defaults(func=func)

    sub.add_parser("bakeoff-report", help="Build the bake-off report from saved results").set_defaults(
        func=cmd_bakeoff_report)

    ins = sub.add_parser("inspect", help="Show matching lines from a saved filing")
    ins.add_argument("ticker")
    ins.add_argument("period", help="Period end date, e.g. 2026-09-29")
    ins.add_argument("pattern", help="Regular expression to search for")
    ins.add_argument("--context", type=int, default=2)
    ins.add_argument("--max", type=int, default=15)
    ins.set_defaults(func=cmd_inspect)

    rv = sub.add_parser("review", help="Open review issues, or apply a reviewer's reply")
    rv.add_argument("action", choices=["open", "apply"])
    rv.set_defaults(func=cmd_review)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ConfigError as exc:
        print(f"Setup needed: {exc}", file=sys.stderr)
        return 2
