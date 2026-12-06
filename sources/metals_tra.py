"""UK Trade Remedies Authority — anti-dumping, countervailing and safeguard
cases on metals.

Discovery: the GOV.UK search API (gov.uk/api/search.json), filtered to the
TRA and ordered by last public update; robots.txt restricts only the human
/search pages. Text comes from the GOV.UK content API.

The TRA investigates and recommends the United Kingdom's trade remedies: the
steel safeguard and its tariff-rate quotas, and anti-dumping and
countervailing duties on steel plate, tin mill products, aluminium foil and
extrusions. It announces each initiation, proposed measure and final
determination here. Its cases on other goods (excavators, lawn mowers,
ceramic tiles) are dropped by the metals title filter, and so are its
corporate pages, board minutes and import statistics.

The Secretary of State's decision on a recommendation is published by the
Department for Business and Trade (see metals_dbt).
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.metals_common import REGION, title_in_scope  # noqa: F401
from sources.metals_common_eu import govuk_candidate, govuk_search, govuk_text

INSTITUTION = "UK Trade Remedies Authority"
DOCUMENT_TYPE = "REGULATOR"

ORG = "trade-remedies-authority"
FETCH = 100
MAX_ITEMS = 25
# Titanium dioxide is a pigment, not the metal.
_NOT_METAL = re.compile(r"titanium dioxide|ironing boards?", re.I)


def _wanted(title: str) -> bool:
    return title_in_scope(title) and not _NOT_METAL.search(title)


def discover(session):
    rows = govuk_search(session, (ORG,), FETCH)
    found: dict[str, Candidate] = {}
    for row in rows:
        c = govuk_candidate("metals-tra", row)
        if c and _wanted(c.title):
            found.setdefault(c.source_id, c)
    if not found:
        raise QuietRun("No metals case among the most recently updated TRA pages", seen=len(rows))
    return f"https://www.gov.uk/api/search.json?filter_organisations={ORG}", list(found.values())[:MAX_ITEMS]


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate)
