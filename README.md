# The Turnout Report

*Restaurants and retailers: are customers showing up, and is the business holding up?*

A free, automated dashboard on the health of U.S. public restaurant and retail chains. It's built on one idea: **people actually showing up and buying is the foundation of these businesses.** When turnout slips, bigger trouble usually follows.

- **Same-Store Vitals:** comp sales, traffic, ticket and store margin, with a badge per chain (True Compounder, Price-Masking Warning, and so on).
- **Company Health:** revenue growth, operating margin, free cash flow, inventory vs. sales and interest coverage, with a Strong / Watch / Stressed grade.

Every number comes from SEC filings and traces back to its source. The full plan is in [`planning/`](planning/).

**Everything runs in the cloud on GitHub Actions.** Nothing is ever run on a local computer.

---

## Status

| Phase | What | Status |
|---|---|---|
| 1 | Fetch and cache filings | ✅ Built |
| 2 | Extract numbers with an LLM, then verify the quotes | ✅ Built (model: Gemini 2.5 Flash) |
| 3 | Derived signals, peers, badges, quarter files | ✅ Built (badges hand-checked for 3 test chains) |
| 4 | Company Health from XBRL | ✅ Built (hand-checked for 3 test chains) |
| 5 | Full universe and backfill | 🚧 Watch list + universe test report built; backfill next |
| 6 | Website | — |
| 7 | Weekly automation | — |

---

## One-time setup: add your SEC identity

The SEC requires a name and email on every request. It's not a password.

1. In this repo on GitHub, go to **Settings → Secrets and variables → Actions**.
2. Click **New repository secret**.
3. Name: `SEC_USER_AGENT`
4. Secret: your name and email, e.g. `Dan Wipert you@example.com`
5. Click **Add secret**.

Add these the same way:

| Secret | Needed for |
|---|---|
| `OPENROUTER_API_KEY` | Phase 2 (reading the filings) |
| `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` | Storing filings in Cloudflare R2 |
| `FRED_API_KEY` | Phase 3 (inflation data). Free: sign up at fred.stlouisfed.org → My Account → API Keys |

---

## How to run it: one button

**Actions** tab → **update report** → **Run workflow** → green **Run workflow** button. That's it.

It also runs by itself every Tuesday morning. Each run, for every chain:
1. downloads any new filings (ones already saved are skipped),
2. reads every quarter not done yet, one group at a time, saving after each group. A quarter the main model fumbles gets one try with the fallback model; anything still failing is simply tried again next run,
3. opens a review issue for any number that needs a human look,
4. refreshes inflation and SEC company facts, then recomputes signals, badges, Company Health and the quarter files.

The run only turns red if something is really wrong (e.g. more than 10% of a group's quarters failed). A few stragglers show in the run's **Summary** and get retried next time.

**Your only regular job: review issues.** Each flagged number shows up under **Issues** (labeled `review`), and GitHub emails you. Each issue shows the value, the quote and the filing text nearby. Reply with one line: `/approve`, `/value -2.9` or `/reject`. Saving your answer and recomputing happen automatically.

<details>
<summary>Other workflows (you normally don't need these)</summary>

| Workflow | What it's for |
|---|---|
| **tests** | Runs the automated tests on every push |
| **apply review** | Saves your review replies (runs automatically) |
| **compute signals** | Recompute only, after a review reply (runs automatically) |
| **fetch filings**, **extract numbers** | Run one step by hand for specific tickers (e.g. redo a chain with "Redo quarters already extracted") |
| **model bake-off** | Compare extraction models (when a model is retired) |

</details>

Saved filings live in Cloudflare R2 and are reused by every run, so nothing is downloaded twice.

---

## What gets saved

```
data/raw/TXRH/2026-09-29/
  manifest.json      what was fetched, from where, and which 8-K was chosen
  periodic.txt       the 10-Q (or 10-K) as plain text  (.htm = original)
  ex99_1.txt         the earnings press release as plain text
  candidates/        every earnings 8-K considered for this quarter
```

**Flags in the Summary** tell you a quarter needs a quick look:

| Flag | Meaning |
|---|---|
| `multiple_8k_candidates` | More than one earnings 8-K was found (e.g. a preliminary release); the pipeline picked one. |
| `low_confidence_8k_choice` | The chosen press release didn't clearly look like quarterly results. |
| `no_earnings_8k_found` | No Item 2.02 8-K in the window; only the 10-Q/10-K was saved. |
| `earnings_8k_has_no_ex99` | The 8-K had no press-release exhibit. |

---

## Project layout

```
planning/      specs and build log (the source of truth)
turnout/       Python package
  sources/     talking to outside data sources (SEC so far)
  filings.py   finding each quarter's 10-Q/10-K and earnings 8-K
  cache.py     saving filings
  text.py      HTML → plain text
  extract/     reading numbers out of filings (LLM + quote checks)
  compute/     calendar quarters, signals, CPI, peers, badges, health (pure math)
  publish/     builds the quarter files the site reads
  cli.py       the commands the workflows run
data/          universe.json (the chains we track), extracted/ (numbers + quotes), history/ (signals per chain), quarters/ (one file per calendar quarter, for the site), xbrl/ (SEC company facts, trimmed)
tests/         automated tests
.github/       the cloud workflows
```
