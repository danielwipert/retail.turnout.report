# Build log

What each phase delivered, plus decisions made while building that refine the spec.

---

## Phase 1: Fetch and cache filings · 2026-11-17

**Delivered**
- Package skeleton (`turnout/`), `pyproject.toml`, `.env.example`, README.
- `data/universe.json`: 30 core chains (8 / 8 / 6 / 8 by group) and 23 watch-list candidates. Each has its group, segment, segment keywords, fiscal calendar and confirmation status. CIKs are filled in by `resolve-ciks`.
- SEC client: polite (~6 requests/sec max), retries on 429 and 5xx errors, needs `SEC_USER_AGENT`.
- Filing discovery: the latest N 10-Q/10-Ks, each paired with the earnings 8-Ks (Item 2.02) that could belong to it. Pages back through older submission files when needed.
- Cache in `data/raw/{TICKER}/{period_end}/` with a manifest, HTML and plain text for each document.
- CLI: `fetch`, `status`, `resolve-ciks`.
- 16 tests, all using sample data (no network).

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-1 | Cache folder named `{fiscal_period}` | Folder named by **period end date** (e.g. `2026-09-29`) | Period end comes straight from the SEC with no guessing. The fiscal label and calendar quarter get attached in Phase 3. |
| B-2 | "The 8-K with Item 2.02 nearest the quarter end" | **All** Item 2.02 8-Ks filed after the period end, within 75 days and no later than 7 days after the 10-Q/10-K, are kept as candidates. Each press release is scored (quarter-results headline +3, comps language +1, "preliminary" −4, monthly-sales wording −2); highest wins, ties go to the latest. | Restaurants often pre-announce at the January ICR conference, and some retailers file monthly sales 8-Ks. "Nearest" would pick the wrong one. Every candidate is kept for audit. |
| B-3 | Exhibit 99.1 only | Saves **all EX-99 exhibits** (99.1 first) | Some chains (e.g. Shake Shack) put results in a shareholder letter, and supplemental tables are often in 99.2. |

**Cloud-only rule (2026-11-17):** Dan doesn't run anything locally. All runs happen on GitHub Actions:
- `tests.yml` runs on every push.
- `fetch.yml` is started with **Run workflow**. It needs a `SEC_USER_AGENT` repo secret. Filings are kept between runs with the Actions cache, uploaded as a downloadable artifact (30 days), and a run summary lists every saved quarter and its flags. Looked-up CIKs are committed back to `data/universe.json`.
- Long-term storage for filings (beyond the Actions cache) is an open decision. Phase 2 needs to read them.

**Live verification (2026-11-17, Actions run 44163075756):** TXRH, WMT and FND each got 8 quarters (2 10-Ks + 6 10-Qs) with one earnings 8-K per quarter, filed 2–6 weeks after the period end, and no flags. A first run flagged 18 quarters `low_confidence` because the "monthly sales" rule matched "thirteen weeks ended", which normal quarterly releases use. Fixed, and the release headline is now in the manifest and the run summary.

Original checklist for the first live run:
1. Every quarter for TXRH, WMT and FND has an `ex99_1.txt` that is clearly the quarterly results release.
2. Any `multiple_8k_candidates` quarters picked the right release.
3. FND's `periodic.txt` contains the "comparable transactions" sentence.

---

## Phase 2: Extract + verify · 2026-11-17

**Decisions (logic gates)**

| Date | Gate | Decision | Why |
|---|---|---|---|
| 2026-11-17 | P2-1 Storage | **Cloudflare R2** for raw filings (`raw/{TICKER}/{period_end}/…`) | Permanent, cheap, already in Dan's stack. Replaces the Actions cache, which evicts after 7 days. |
| 2026-11-17 | P2-2 Model | **Bake-off of 3 models** on the saved quarters; keep the cheapest with zero suspected false passes | Pick on our own data; the model id lives in `data/settings.json`. |
| 2026-11-17 | P2-3 Input | **Keyword snippets first**; any field still missing gets one retry on the full documents | Cheaper and more accurate for small models. Quotes are always checked against the full filing. |
| 2026-11-17 | P2-4 Review | **One GitHub Issue per flagged field**; owner replies `/approve`, `/value X` or `/reject` | Works from any browser or phone, with email notifications and a permanent record. |

**Delivered**
- `turnout/storage.py`: R2 sync (`storage pull` / `storage push`). The pipeline still works on `data/raw/` locally inside each run.
- `turnout/extract/`: fields + strict JSON schema, keyword snippets, OpenRouter extractor (Protocol, temperature 0, structured output, provider must support it), deterministic checks (spec 5.2: quote exists, number in quote incl. `(x)%` and basis points, sign vs words, range, segment keyword in or just before the quote), derived ticket = comp − traffic when ticket isn't stated, arithmetic flag.
- `turnout/extract/bakeoff.py`: per-model verified / flagged / missing / cost, and "suspected false pass" = a verified value that disagrees with the majority of the other models.
- `turnout/review.py`: opens review issues (value, quote, reasons, nearby filing text, SEC links) and applies replies.
- Workflows: `fetch filings` (now uses R2), `model bake-off`, `extract numbers`, `apply review` (runs on owner comments on `review` issues).
- Results: `data/extracted/{TICKER}/{period_end}.json` (committed). Bake-off results: `data/bakeoff/`.

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-4 | Review via CLI | Review via GitHub Issues | Decision P2-4 + cloud-only rule. |
| B-5 | Results in `data/quarters/` | Raw extraction results in `data/extracted/`; `data/quarters/` is built in Phase 3 | Keeps "what the filing said" separate from computed signals. |
| B-6 | Status values verified / derived / approved_manual / missing | Adds `flagged` (awaiting review) and `rejected` | Needed for the review loop. |
| B-7 | Segment match = keyword in quote | Keyword in the quote **or within ~2,000 characters before it** | Segment names usually sit in a heading above the sentence. |

**Run order for the first time:** `fetch filings` (fills R2) → `model bake-off` → set `extraction_model` in `data/settings.json` → `extract numbers`.

**Fixes after the first live test (2026-11-17):** quotes from table rows failed "quote in filing" because the model wrote cell separators differently. `normalize()` now ignores `|` and spacing before `%`. The segment lookback was widened from 2,000 to 6,000 characters (TXRH's "Company restaurants" heading sits above a long table). The full-text retry is capped at 150k characters per document. Gemini 2.5 Flash on 3 TXRH quarters returned the right values (Q3 2026: comp 4.4, traffic 0.7, check 3.6) for about $0.02.

**Bake-off run 1 (2026-11-17) hit its 60-minute limit.** Models ran one after another, and gpt-oss-20b was slow (about 800s for 27 calls), sometimes returned empty answers, and overflowed its 131k context on WMT full-text retries. Fixes: models now run as **parallel jobs**; full-text retry is capped at 80k characters per document; empty answers are retried; `max_tokens` is 4000. The quote check gained a **token-order fallback**: every word and number of the quote must appear in order in the filing, with at most 3 tokens between each. That handles table rows with blank cells, zero-width characters and trailing punctuation, while still rejecting paraphrases. Saved answers are now **re-checked for free** with the current checker whenever a run reuses them.

**Model locked (2026-11-17, gate P2-2b): Gemini 2.5 Flash** (`data/settings.json`). Bake-off over 24 quarters: verified 108 / flagged 2 / not found 10 at $0.22. Flash-Lite: 106 / 9 / 5 at $0.24. gpt-oss-20b: 105 / 9 / 3 at $0.05, but it made real errors (e.g. TXRH check 5.8 vs 1.8) and reworded quotes.

**Definition gaps found by the bake-off and fixed with per-chain `field_notes`** in `data/universe.json`, which are injected into the prompt:
- TXRH: use "Company restaurants (all concepts)" (comps 4.3% in Q3 2026; 737 company restaurants), not the Texas Roadhouse-brand row (4.4%; 664).
- WMT: Walmart U.S. comp sales ex-fuel, Transactions, Average ticket; Walmart U.S. unit count (not Sam's Club); margin = consolidated gross profit rate.
- FND: comparable transactions and average ticket; warehouse-format store count.
- New prompt rules for all chains: prefer ex-fuel figures; prefer the quarter over year-to-date.
Other chains get notes as they're onboarded in Phase 5.

**Bake-off workflow bug fixed:** each parallel job's artifact contained stale copies of the other models' folders, which overwrote re-checked results when merged. Each job now uploads only its own folder.

**Known gap:** Q4 (10-K) quarters often have no Q4-only traffic or check figure, and all models agree. These stay "missing", never guessed.

**Verified-but-wrong values found on the first real extraction, and the guards added:**
- WMT store count picked "Retail square feet at period end | 698" (Walmart U.S. square footage in millions). → Counts quoting square feet are rejected, and a count's quote must contain a store/restaurant/unit word.
- TXRH store count picked "Total restaurants | 840" (includes franchises). → Per-chain `quote_must_include` (TXRH `ending_units` must say "company") plus sharper notes.
- **Neighbour-quarter check** (`check_series`): a store count more than 15% away from **both** adjacent quarters, or a margin more than 4 points away from both, is flagged for review. This catches "right number, wrong row" that a quote check can't see.
- Review issues that no longer apply after a re-extraction are closed automatically.
- Open question for Dan: FND Q2 2026 GAAP gross margin is 48.2% because of a one-time tariff refund (adjusted: 43.7%).

**Decision P2-5 (2026-11-17): margin basis.** When a company reports both GAAP and adjusted (non-GAAP) margin for the quarter, use **adjusted**; otherwise GAAP. Every margin records `basis: adjusted | gaap`, read deterministically from the quote. Why: one-time items (e.g. FND's Q2 2026 tariff refund: GAAP 48.2% vs adjusted 43.7%) would otherwise trigger false margin-expansion badges. Spec §4.1 `margin_pct` is refined by this.

---

## Phase 3, step 1: Calendar mapping + derived signals · 2026-12-06

**Delivered**
- `turnout/compute/calendar.py`: each quarter gets the calendar quarter holding most of its days (spec 6.3).
- `turnout/compute/derive.py`: `net_unit_growth_pct`, `margin_yoy_bps`, `price_masking_spread` (spec 4.2), per quarter, with provenance (value, quote, source, accession, status) for every input.
- CLI `compute` and workflow **compute signals** (runs after `extract numbers` / `apply review`, or by hand). Output: `data/history/{TICKER}.json` (spec 8.2), one file per chain, all quarters oldest first. No timestamp in the file, so a re-run with no new data commits nothing.
- 17 new tests.

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-8 | Majority-of-days rule (needs the quarter's start date) | Start = the day after the chain's previous quarter ended, when that was 80–120 days earlier. Otherwise assume 13 weeks (91 days) and mark `start_basis: assumed_13_weeks`. | Filings give us the period end only. The previous quarter end is exact and handles 12/13/14/16-week quarters. Only the oldest saved quarter of each chain uses the assumption. |
| B-9 | (silent on ties) | An exact 50/50 split goes to the later quarter (the one holding the period end). | Needs a rule; rare. |
| B-10 | Year-ago = t−4 | Year-ago = same calendar quarter one year earlier, and it must have ended 350–380 days before. If two fiscal quarters land in one calendar quarter, no YoY for them (`calendar_collision`). | Survives 53-week years and gaps in our data without silently pairing the wrong quarters. |
| B-11 | Inputs: verified / derived / approved_manual | Same. Flagged and rejected values are left out and listed under `excluded_inputs` (with the review issue number). | A number waiting for review never feeds a signal. |
| B-12 | `margin_type` per chain | From the group: restaurants → `restaurant_level`, retail → `gross`. | Matches the per-chain notes for the 3 test chains; can become a per-chain field in Phase 5 if a chain differs. |
| B-13 | (P2-5 margin basis) | When the margin basis changes between the two quarters (adjusted vs GAAP), `margin_yoy_bps` is still computed and a note is added. | Under P2-5, "adjusted when reported, else GAAP" is treated as one series. FND Q2 2026 is the one case so far. |
| B-14 | `fiscal_period` label (e.g. FY2026-Q3) | Not built yet. `period_end_date` and `calendar_quarter` are stored. | Fiscal year naming differs by company (Walmart's FY2027 ends Jan 2027). Will be added with the Phase 3 JSON output. |

**Known limitation:** margins are reported to one decimal, so `margin_yoy_bps` can differ from the company's own bps figure by up to ~10 bps (e.g. WMT Q1 FY27: we compute +10 from 24.2 → 24.3; Walmart says +6 bps).

**First results (3 test chains):** TXRH 2026-Q3 margin +30 bps matches the press release ("increased 30 basis points"). TXRH store growth for 2026-Q3 is blank until review issue #7 (store count) is answered.

**Next in Phase 3:** CPI from FRED → `real_ticket_growth_pct` (needs `FRED_API_KEY` and decision O-1), peer medians, badges, `data/quarters/{YYYY-Qn}.json`.

---

## Phase 3, step 2: CPI and real ticket growth · 2026-12-06

**Decision O-1 (2026-12-06): A.** Mass, Club & Value deflator = 50/50 average of CPI-U Food at Home (`CUUR0000SAF11`) and Commodities less food & energy (`CUUR0000SACL1E`), as the spec's default. Why: honest about what these stores sell, same for every chain in the group, and every number can be checked by hand. A chain that looks clearly off can later get its own sales-mix weights.

**Delivered**
- `turnout/sources/fred.py`: FRED client behind a `FredSource` Protocol (key from `FRED_API_KEY`; error messages never include the key).
- `turnout/compute/cpi.py`: monthly YoY from NSA index levels, quarterly = average of the 3 months (spec 6.1), group deflators.
- `real_ticket_growth_pct = comp_ticket_pct − group CPI YoY` for the quarter's calendar quarter (spec 4.2). Each quarter in `data/history/` now carries a `cpi` block showing the series, weights and quarterly values used.
- CLI `fetch-cpi` → `data/macro/cpi.json` (raw monthly index levels from Jan 2022, committed so every deflator can be re-checked). The **compute signals** workflow runs it first when the `FRED_API_KEY` secret exists, and otherwise uses the saved file.
- 9 new tests.

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-15 | Quarterly CPI = average of 3 monthly YoY % | Same; if any of the 3 months isn't published yet, the quarter's CPI is null (no partial average) | Missing input → no number. The newest quarter fills in once BLS publishes its last month. |
| B-16 | (silent on rounding) | Each series' quarterly YoY is rounded to 2 decimals, the blend is built from those, and `real_ticket_growth_pct` is rounded to 1 decimal like the ticket it comes from | Anyone can rebuild the blend from the numbers shown. |

**Not built yet:** sector context lines (spec 6.2, display only). They'll come with the site.

---

## Phase 3, step 3: Peers, badges, quarter files · 2026-12-06

**Delivered**
- `turnout/compute/peers.py`: `peer_share_delta_pct` = comp − median comp of the other core chains in the same group and calendar quarter; null with a reason when fewer than 3 peers have data (spec 4.2). Each quarter records which peers and median were used.
- `turnout/compute/badges.py`: primary badge (first match wins, worst news first), null rule, `also:` tags, Cannibalization Alert, Derived Ticket, Insufficient data (spec 7.1, 7.2). Watch-list chains get no badge.
- `turnout/publish/build_json.py` → `data/quarters/{YYYY-Qn}.json` (spec 8.1), one file for every calendar quarter we have data for. Badges and peer deltas are also written into each quarter of `data/history/{TICKER}.json` for the chain pages.
- `compute` now does everything in one pass (histories → peers → badges → quarter files). The `--tickers` option was removed: peers need every chain, so a partial run would give wrong medians.
- 16 new tests (84 total).

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-17 | `generated_at` in the quarter file | Only changes when the file's content changes | A re-run with no new data commits nothing. |
| B-18 | (silent) Chains with no quarter for that calendar quarter yet | Listed under `not_yet_reported` with their latest calendar quarter | Makes "not reported yet" visible instead of the chain silently disappearing (WMT's Aug–Oct 2026 quarter wasn't fetched when Phase 2 last ran). |
| B-19 | `fiscal_period` (e.g. FY2026-Q3) | `null` for now | Fiscal-year naming differs by company. Phase 4's XBRL company facts carry the SEC's own `fy`/`fp` per filing (by accession), so the label will come from there, not from a guess. |
| B-20 | `health` block | `null` until Phase 4 | |
| B-21 | `watch_list` | `[]` until Phase 5 | |
| B-22 | `sector_context_yoy` | `{}` | Open item O-3 (FRED IDs) not decided; display only. |
| B-23 | `peer_medians` | Median of every core chain in the group with data (display only), with `n`. Per-chain deltas still leave the chain itself out. | Matches the spec example. |

**Hand-check (done when: "correct badges")**

| Chain | Quarter | Inputs | Badge | Why |
|---|---|---|---|---|
| TXRH | 2026-Q3 | traffic +0.7, spread 2.9, real ticket +0.2, margin +30 | Stable / Transitional | Traffic not > 1.5 and not negative. Matches the spec 8.1 example. |
| TXRH | 2026-Q2 | traffic +3.0, real ticket −0.3 | Traffic Share Stealer | Traffic > 1.5, real ticket ≤ 0 |
| FND | 2025-Q2 | comp +0.4, traffic −3.3, spread 7.1 | Price-Masking Warning | All three conditions met; distress can't fire (no year-ago margin) |
| FND | 2026-Q3 | comp −1.4, traffic −2.9, margin +30, store growth +7.6 | Stable + Cannibalization Alert | Margin up, so not distress; comp negative, so not price-masking; growth > 6 with traffic < −1.5 |
| WMT | 2025-Q3 | traffic +1.8, real ticket +0.7, margin 0 | True Compounder | All three met (margin ≥ 0) |
| WMT | 2026-Q2 | traffic +1.5 | Stable / Transitional | Thresholds are strict: 1.5 is not > 1.5 |

**Known gap:** WMT 2025-Q4 is Stable only because its CPI is null (BLS never published October 2025 CPI after the shutdown). With traffic +2.6, it would otherwise be a Compounder or Stealer. The same gap will hit every chain's 2026-Q4. To be decided before that report (new open item O-8).

**Peers:** every group has only 1 test chain, so `peer_share_delta_pct` is null everywhere. It fills in at Phase 5.

---

## Extraction model retired · 2026-12-09

**What happened:** the 2026-12-09 `extract numbers` run tried WMT's new quarter (period end 2026-10-31) and got `HTTP 404: google/gemini-2.5-flash is no longer available on OpenRouter`. The other 23 quarters reused their saved answers and were re-checked by code, so no data was lost. The run still showed green, because the workflow piped the command through `tee`, which hides its exit code.

**Decision P2-6 (2026-12-09): A.** Run a new bake-off with current cheap models and pick by the P2-2 rule (zero suspected false passes, no errors, ≥ 90% of the best verified count, then cheapest). Candidates: `google/gemini-3.8-flash`, `deepseek/deepseek-v4.1-flash`, `anthropic/claude-haiku-5.5`, `openai/gpt-6-luna`. Why: picks on our own data again, and costs about a dollar.

**Changes**
- `extraction_model` set to `null` in `data/settings.json` until the bake-off picks a winner (extraction stops with a clear message instead of a 404 per quarter).
- **Availability check:** `bakeoff` first checks OpenRouter's public model list and stops if a candidate is retired, misspelled, or lacks structured (JSON schema) output, which our extractor requires. The bake-off report adds an "On OpenRouter now" column. Retired models' saved answers still count as votes in the agreement check, but can't be recommended. (Without this, the report would have recommended the retired Gemini 2.5 Flash again, from its saved results.)
- **`extract numbers` turns red** when any quarter fails. Quarters that worked are still saved and review issues still open.
- 2 new tests (86 total).

### Bake-off result (2026-12-09) → `deepseek/deepseek-v4.1-flash`

**Run:** 4 candidates on the 25 saved quarters (3 chains × 8, plus WMT's new 2026-10-31 quarter).

- `anthropic/claude-haiku-5.5` and `openai/gpt-6-luna` **never ran**: every call returned "No endpoints found that can handle the requested parameters". They're listed with structured output, but no provider accepts the full set we send (we fix `temperature` and set `require_parameters`). The availability check now also requires `temperature` and `max_tokens`, so this is caught before a run.
- **The first report said "none passed", wrongly.** It pooled saved answers from November's models, which predate the TXRH store-count and P2-5 margin fixes. Those stale answers outvoted correct new ones (e.g. TXRH store count 608, brand row, vs 666, all company restaurants).

**Fix:** the report now (1) counts only the current candidates from `data/settings.json`, and (2) uses our current data (verified, derived or human-approved values in `data/extracted/`) as the reference wherever it has the field, falling back to model agreement elsewhere. Old model folders stay in `data/bakeoff/` for the record.

**Rescored:**

| Model | Match current data | Disagree | Missing | Cost |
|---|---|---|---|---|
| `deepseek/deepseek-v4.1-flash` | 107 | 1 | 12 | $0.16 |
| `google/gemini-3.8-flash` | 98 | 1 | 11 | $0.86 |

**The one disagreement, settled by hand:** WMT 2025-10-31 `comp_sales_pct`. Current data says **4.8**, from the 10-Q ("comparable sales growth of 4.8%"), which **includes fuel**. Both models say **4.5**, from the press release's "Comp sales (ex. fuel)" row, which is what WMT's field note asks for. **The models are right; our saved value was wrong.** With that settled, both have zero false passes, and the P2-2 rule (cheapest with zero false passes, no errors, ≥ 90% of the best verified count) picks **DeepSeek v4.1 Flash**, which is also 5× cheaper and verified the most values.

Both models also read TXRH 2026-09-29 store count as **737** (all company restaurants), which clears review issue #7 on re-extraction.

**Next:** re-extract all quarters with the new model (`extract numbers` with "ask again" ticked, about $0.16), so every number comes from one model and the WMT value is corrected.

---

## Phase 4: Company Health · 2026-12-09

**Delivered**
- `turnout/sources/xbrl.py`: downloads SEC company facts and keeps only USD facts from 10-Q/10-K filings for the spec's tags (plus debt, see B-27). Saved to `data/xbrl/{TICKER}.json` and committed, so every health number traces to a tag and an accession.
- `data/xbrl_overrides.json`: per-ticker tag overrides (empty for now), tried before the spec's list.
- `turnout/compute/health.py`: quarter math, TTM, the five metrics, the grade with its triggers, and the 7A.5 checks.
- `fetch-xbrl` command; the **compute signals** workflow runs it before computing (needs `SEC_USER_AGENT`, already a secret).
- Each quarter in `data/history/` gets a full `health` block (values, tags, methods, source accessions, TTM sums) and its `fiscal_period`. `data/quarters/` gets the spec 8.1 health fields.
- 14 new tests (102 total).

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-24 | Q4 = year − 9 months; cash flow = this YTD − last YTD | One rule for every flow item: use a fact covering exactly this quarter if there is one ("direct"); otherwise subtract two facts with the same start date ending this quarter and last quarter ("ytd_difference") | Gives exactly the spec's two cases, and also handles companies that tag a Q4 figure directly. The method is recorded per value. |
| B-25 | (silent) Same period in several filings | Most recently filed value wins | Later filings repeat earlier periods as comparatives, sometimes restated. Using the latest keeps YoY comparisons on the company's current basis. The accession is recorded. |
| B-26 | `fiscal_period` | From the XBRL `fy`/`fp` of the filing whose period end matches; a filing's period end = the latest end date among its facts | The SEC's own label (e.g. Walmart's quarter ending Oct 2026 = FY2027-Q3), not a guess. Closes B-19. |
| B-27 | `"no_debt"` when interest ≤ 0, or missing with no debt | `"no_debt"` when TTM interest ≤ 0, or interest isn't reported and the debt balance (`LongTermDebt` → `LongTermDebtNoncurrent` → `LongTermDebtAndCapitalLeaseObligations`) is 0. Otherwise null. | A missing interest tag alone isn't proof of no debt. |
| B-28 | TTM = last 4 quarters | Only when the 4 quarters are back to back (no gap in the filings) | Never sums across a hole. |
| B-29 | Checks "flag for review" | Recorded in each quarter's `health.flags` and the run summary; not GitHub review issues yet | Keeps review issues for extracted numbers until we see how often these fire. Revisit in Phase 5. |
| B-30 | Health matched to quarters | By period end, allowing ±3 days | XBRL and filing dates normally match exactly; this absorbs one-off differences. |

**Done when:** test chains' health numbers match their 10-Q/10-K by hand, and "quarters add up" passes. Pending the first run with real SEC data.

### First run on real data and hand-check (2026-12-09)

**Fix:** debt tags are left out of the tag-continuity check. WMT and FND switch between `LongTermDebt` (10-Q) and `LongTermDebtNoncurrent` (10-K) every few quarters, and debt only feeds the "no_debt" test, so these flags were noise.

**Hand-check** (values compared with the companies' reported quarterly results):

| Chain | Quarter | Our value | Reported | Method |
|---|---|---|---|---|
| TXRH | FY2026-Q3 | revenue growth **+9.5%** ($1,573.1M) | +9.5% (spec 8.1) | direct |
| WMT | FY2025-Q3 | revenue **$169.6B** | $169.6B | direct |
| WMT | FY2025-Q4 | revenue **$180.6B** | $180.6B | year − 9 months |
| WMT | FY2026-Q3 | revenue **$179.5B** | $179.5B | direct |
| FND | FY2025-Q3 | net sales **$1,179.5M** | $1.18B | direct |

**Quarters add up:** passes for every 10-K year we have (TXRH FY2024, FY2025; WMT FY2025, FY2026; FND FY2024, FY2025).

**Latest grades:** TXRH FY2026-Q3 Strong; FND FY2026-Q3 Strong; WMT FY2027-Q3 Watch (`fcf_margin_ttm_pct 1.7`, under the 2.0 line). Plausible: Walmart's capex runs close to its operating cash flow.

**Known gaps (honest nulls, not bugs):**
- TXRH stopped tagging an interest expense after 2025 (it reports net interest income) and drew $50M of debt in 2026, so `interest_coverage_ttm` is null rather than `"no_debt"`.
- FND stopped tagging `InterestExpenseNonoperating` after FY2026-Q1, so coverage is null for the last two quarters.
- Neither changes a grade (Strong needs revenue, operating margin and FCF only). If coverage matters for the site, a per-ticker override in `data/xbrl_overrides.json` can add a net-interest tag; revisit in Phase 5 across all chains.

---

## Phase 5, step 1: Watch list through compute + universe test report · 2026-12-11

**Delivered**
- **Watch-list chains** go through compute: `data/history/{TICKER}.json` keeps comp %, traffic and ticket direction (`up` / `down` / `flat`, anything else ignored) with their quotes, plus the full Company Health block. No vitals signals, peer comparison or badge (spec 3.2). Quarter files fill `watch_list` in the spec 8.1 shape. Watch-list comps are not part of the peer medians.
- **Universe test report**, `data/universe_report.md`, rebuilt on every compute run, with totals in the run summary. Per chain, its last 4 extracted quarters against the inclusion rule. Verdicts: pass / pending review / fail / not enough quarters, with the reason and a quarter-by-quarter grid. It notes when a chain fails only in fiscal Q4, when a failing core chain would pass the watch-list rule, and ○ chains still to confirm. It never moves chains; that's a decision.
- The `tickers` box in **fetch filings** and **extract numbers** accepts group names (`limited_service`, `full_service`, `mass_club_value`, `home_specialty`), so the backfill can run one group at a time.
- 12 new tests (114 total).

**Refinements to the spec**

| # | Spec said | Built as | Why |
|---|---|---|---|
| B-31 | Core rule: ticket % or price/mix % reported | A ticket worked out as comp − traffic doesn't count toward the rule | The rule is about what the company reports. |
| B-32 | Watch rule: traffic and/or ticket direction | Either direction stated (in words or numbers) passes that quarter | Matches "and/or". |
| B-33 | (silent) Promotion test for watch-list chains | Not tested yet: watch-list chains are only asked for comp + directions, so the report can't see a numeric traffic. | Promotion needs the core fields; revisit at the January re-check. |

**First finding (before the full run):** TXRH and FND fail the core rule only because of fiscal Q4. Both report traffic in their **10-Q** tables, and the 10-K shows the full year, not Q4 on its own, so a Q4 traffic number never appears in an SEC filing. WMT reports traffic in its press release, so its Q4 is fine. Likely to affect many chains: decide after the full run (new open item O-9).

---

## One-button update (Phase 7 pulled forward) · 2026-12-11

**Why:** running the backfill meant clicking separate workflows in a set order, one group per run, waiting for each, and reading red ticks that meant "a few quarters need another try". Too much plumbing exposed for a weekly job. The pipeline's checks stay the same; only how it's driven changes.

**Delivered**
- **`update report` workflow** (`.github/workflows/update.yml`): fetch new filings for all chains → extract every quarter not done yet, one group at a time, committing after each group (a stop part-way loses at most one group) → open review issues → refresh CPI + XBRL → compute. No inputs. Runs every Tuesday 11:23 UTC, or by hand.
- **Fallback model:** `data/settings.json` `fallback_model` = `google/gemini-3.8-flash` (bake-off runner-up, zero false passes). If the main model fails a quarter after its 3 tries, the fallback gets one try. Saved answers from either model are reused, so only new quarters cost anything.
- **Red means broken:** `extract` exits non-zero only when more than 10% of the quarters it tried failed. Fewer failures are listed in the summary and retried next run.
- **Blank / cut-off answers:** the first `limited_service` batch lost 14 of 120 quarters to DeepSeek returning empty or truncated JSON. `max_tokens` raised from 4,000 to 12,000 (models that "think" first spend part of it before answering), and the error now records the `finish_reason`.
- README rewritten around the one button; the other workflows are tucked under "you normally don't need these".
- 4 new tests (118 total).

Phase 7's remaining piece (detect new filings between weekly runs) is not needed while the weekly run picks them up.
