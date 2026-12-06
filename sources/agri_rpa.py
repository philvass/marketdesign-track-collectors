"""UK Rural Payments Agency — tariff-rate quota notices and import licensing.

Discovery: the GOV.UK search API (gov.uk/api/search.json), filtered to the
Rural Payments Agency and ordered by last public update; text from the GOV.UK
content API. Both are the documented JSON interface; robots.txt restricts
only the human search pages.

The RPA administers the United Kingdom's agricultural tariff-rate quotas. Its
"Notice to Traders" series announces, quota by quota, the allocation
coefficients and the quantities available for cereals, rice, sugar, milk
products, beef, pigmeat and poultrymeat, and its guidance pages set the rules
for import and export licences and for the quota year.

Nearly everything else the agency publishes is the terms of English farm
grant schemes (hundreds of pages, updated in bulk), so those formats are
rejected in the query, and a title must name an in-scope commodity together
with a trade instrument. Notices on garlic, olive oil and other products the
monitor does not carry are dropped by the shared out-of-scope list.

GOV.UK pages are revised in place; the date is the last public update.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun, slugify
from sources.agri_common import REGION  # noqa: F401
from sources.agri_common_eu import GOVUK, GOVUK_SEARCH, excluded, govuk_rows, govuk_text, rule_in_scope

INSTITUTION = "UK Rural Payments Agency"
DOCUMENT_TYPE = "REGULATOR"

ORG = "rural-payments-agency"
_REJECT = ["farming_grant", "countryside_stewardship_grant", "organisation", "form",
           "complaints_procedure", "document_collection", "statistics", "official_statistics",
           "transparency", "corporate_report", "foi_release"]
_QUOTA = re.compile(r"\btariff[- ]rate quotas?\b|\btrqs?\b", re.I)
# Farm-scheme and holding administration, which also names cattle and cereals.
_SCHEME = re.compile(
    r"\b(ear tags?|carcase|grading|stewardship|sfi\d*|sustainable farming|capital grants?|"
    r"delinked|basic payment|county parish|holding|moorland|grassland|hedgerow|"
    r"school milk|rural payments service)\b", re.I)

_DESCRIPTIONS: dict[str, str] = {}


def _keep(title: str) -> bool:
    if _SCHEME.search(title) or excluded(title):
        return False
    return bool(_QUOTA.search(title)) or rule_in_scope(title)


def discover(session):
    rows = govuk_rows(session, ORG, reject_format=_REJECT)
    found: dict[str, Candidate] = {}
    for row in rows:
        if not _keep(row["title"]):
            continue
        sid = f"agri-rpa-{slugify(row['link'].rstrip('/').split('/')[-1])}"
        _DESCRIPTIONS[sid] = row["description"]
        found.setdefault(sid, Candidate(sid, row["title"], row["date"], f"{GOVUK}{row['link']}"))
    if not found:
        raise QuietRun("No quota or licensing notice among the most recently updated RPA pages",
                       seen=len(rows))
    return f"{GOVUK_SEARCH}?filter_organisations={ORG}", list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _keep(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate.url, candidate.title,
                      _DESCRIPTIONS.get(candidate.source_id, ""))
