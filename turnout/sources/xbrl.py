"""SEC XBRL company facts (spec 2, 7A.1).

Downloads `companyfacts` for a company and keeps only the us-gaap tags the health
layer can use, so the saved file is small enough to commit and every number can be
traced to its tag and accession.
"""

from __future__ import annotations

from turnout.sources.sec import Fetcher, cik10

COMPANYFACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik10}.json"

# Concept -> tags to try, in order (spec 7A.1). Debt is used only to tell
# "no debt" apart from "interest not reported".
CONCEPT_TAGS: dict[str, list[str]] = {
    "revenue": ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet"],
    "operating_income": ["OperatingIncomeLoss"],
    "operating_cash_flow": ["NetCashProvidedByUsedInOperatingActivities"],
    "capex": ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"],
    "inventory": ["InventoryNet", "InventoryFinishedGoods"],
    "interest_expense": ["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"],
    "debt": ["LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"],
}

FORMS = {"10-Q", "10-K", "10-Q/A", "10-K/A"}
KEEP_KEYS = ("start", "end", "val", "accn", "fy", "fp", "form", "filed")


def tags_for(concept: str, overrides: dict | None = None) -> list[str]:
    """Override tags (if any) come first, then the spec's list."""
    extra = (overrides or {}).get(concept, [])
    return list(dict.fromkeys([*extra, *CONCEPT_TAGS[concept]]))


def trim(companyfacts: dict, overrides: dict | None = None) -> dict:
    """Keep only USD facts from 10-Q/10-K filings for the tags we use."""
    gaap = companyfacts.get("facts", {}).get("us-gaap", {})
    wanted = {t for c in CONCEPT_TAGS for t in tags_for(c, overrides)}
    kept: dict[str, list[dict]] = {}
    for tag in sorted(wanted):
        facts = gaap.get(tag, {}).get("units", {}).get("USD", [])
        rows = [{k: f[k] for k in KEEP_KEYS if k in f} for f in facts if f.get("form") in FORMS]
        if rows:
            kept[tag] = sorted(rows, key=lambda r: (r["end"], r.get("start", ""), r.get("filed", "")))
    return {
        "_about": "SEC XBRL company facts, trimmed to the us-gaap tags used by the health layer "
                  "(spec 7A.1). USD only, 10-Q/10-K filings only. Rebuilt by `fetch-xbrl`.",
        "cik": companyfacts.get("cik"),
        "entity_name": companyfacts.get("entityName"),
        "facts": kept,
    }


def fetch_companyfacts(fetcher: Fetcher, cik: str) -> dict:
    return fetcher.get_json(COMPANYFACTS_URL.format(cik10=cik10(cik)))
