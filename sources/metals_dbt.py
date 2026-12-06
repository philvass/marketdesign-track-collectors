"""UK Department for Business and Trade — steel measures, trade remedies
decisions and critical minerals policy.

Discovery: the GOV.UK search API, filtered to the department and ordered by
last public update (robots.txt leaves /api open). Text comes from the GOV.UK
content API, with the first PDF attachments.

The department makes the United Kingdom's metals rules: the steel trade
measure that replaced the safeguard, the Secretary of State's trade remedies
notices (the legal act that imposes, varies or revokes a duty after a Trade
Remedies Authority recommendation), the steel strategy, the critical minerals
strategy, and the notices to importers on sanctioned Russian metals. It
publishes several hundred pages a quarter on every sector, so only titles
that name a metal or a metals instrument pass. Grant programmes, lists of
companies awarded compensation, statistics and collections are dropped.

GOV.UK pages are revised in place; the date is the last public update.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.metals_common import REGION, title_in_scope  # noqa: F401
from sources.metals_common_eu import govuk_candidate, govuk_search, govuk_text

INSTITUTION = "UK Department for Business and Trade"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

ORG = "department-for-business-and-trade"
FETCH = 300
MAX_ITEMS = 25
_NOT_RULE = re.compile(
    r"accelerator|programme:|\bfund\b|companies (?:and products )?awarded|demand assessment|"
    r"factsheets?|trade mission|export opportunit|titanium dioxide", re.I)


def _wanted(title: str) -> bool:
    return title_in_scope(title) and not _NOT_RULE.search(title)


def discover(session):
    rows = govuk_search(session, (ORG,), FETCH)
    found: dict[str, Candidate] = {}
    for row in rows:
        c = govuk_candidate("metals-dbt", row)
        if c and _wanted(c.title):
            found.setdefault(c.source_id, c)
    if not found:
        raise QuietRun("No metals item among the most recently updated DBT pages", seen=len(rows))
    return f"https://www.gov.uk/api/search.json?filter_organisations={ORG}", list(found.values())[:MAX_ITEMS]


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate)
