"""US Federal Register — tariffs, export controls and critical-minerals
actions on metals.

Discovery: the Federal Register API (federalregister.gov/api/v1, stable JSON,
no key; robots.txt restricts only the site's search pages, not the API).
Three reads, deduplicated on document number:

  1. everything from the Bureau of Industry and Security, the US Trade
     Representative and the Executive Office of the President — Section 232
     inclusions and procedures, export controls and Section 301 actions (the
     presidential proclamations that set the steel, aluminium and copper
     tariffs are left to metals_whitehouse, which has them days earlier);
  2. Commerce Department documents mentioning Section 232;
  3. any agency's documents mentioning critical minerals (Interior's
     critical-minerals list, Energy, Defense).

The shared metals title filter then keeps the metals items. Deliberately not
read: the International Trade Administration's anti-dumping and
countervailing-duty casework. It publishes ten or more notices a day on
individual steel products (administrative reviews, sunset reviews,
preliminary and final results); a title that reaches this adapter through
reads 2 or 3 and is one of those is dropped.
"""
from __future__ import annotations

import re

from core import Candidate, CollectorError, QuietRun
from sources.metals_agri_common import fedreg_candidate, fedreg_search, fedreg_text
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "US Federal Register (metals: BIS, USTR, President, Commerce)"
DOCUMENT_TYPE = "REGULATOR"

LISTING = "https://www.federalregister.gov/api/v1/documents.json"
READS = (
    {"agencies": ["industry-and-security-bureau",
                  "trade-representative-office-of-united-states",
                  "executive-office-of-the-president"]},
    {"agencies": ["commerce-department"], "term": '"section 232"'},
    {"term": '"critical minerals"', "type": ["RULE", "PRORULE", "PRESDOCU", "NOTICE"]},
)

# Case-by-case trade-remedy administration, not a rule.
_CASEWORK = re.compile(
    r"\b(administrative reviews?|sunset reviews?|expedited (?:first|second|third|fourth|fifth) |"
    r"preliminary results|final results|rescission|changed circumstances|scope ruling|"
    r"new shipper|less[- ]than[- ]fair[- ]value investigation|postponement of|"
    r"initiation of (?:antidumping|countervailing|less)|meeting of|advisory committee|"
    r"order denying export privileges|denial of export privileges)\b", re.I)


def is_out_of_scope(candidate: Candidate) -> bool:
    return bool(_CASEWORK.search(candidate.title)) or not title_in_scope(candidate.title)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for n, conditions in enumerate(READS):
        try:
            results = fedreg_search(session, **conditions)
        except CollectorError:
            if n == 0:
                raise
            continue
        seen += len(results)
        for item in results:
            # Proclamations and orders are read at the source, days earlier,
            # by metals_whitehouse; yielding them here too would send each twice.
            if item.get("type") == "Presidential Document":
                continue
            c = fedreg_candidate("metals-fr", item)
            if c and not is_out_of_scope(c):
                found.setdefault(c.source_id, c)
    if not found:
        raise QuietRun("No metals document among the newest Federal Register items read", seen=seen)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return fedreg_text(session, candidate)
