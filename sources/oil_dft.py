"""UK Department for Transport — the fuel mandates: Renewable Transport Fuel
Obligation, Sustainable Aviation Fuel Mandate, maritime fuel regulation and
motor-fuel quality rules.

Discovery: the GOV.UK search API (gov.uk/api/search.json), filtered to the
department and to the document types in which policy is made, ordered by last
public update. It is the documented JSON interface to GOV.UK; robots.txt
restricts only the human /search/all pages. Text comes from the GOV.UK
content API, which returns the page body, the outcome of a consultation and
its attachments; the first PDF attachment is read as well.

The department sets how much renewable fuel suppliers of petrol, diesel and
jet fuel must supply (the RTFO and the SAF Mandate), which fuels and
feedstocks count, the buy-out prices, and the composition of motor fuel (E10,
the Motor Fuel regulations). Nearly everything else it publishes is roads,
rail, aviation security and statistics, so the title and the official summary
must name a fuel rule. Research studies, funding announcements, statistics
and transparency data are not requested (the document-type filter) or are
dropped by title.

GOV.UK pages are revised in place. The date is the last public update, so a
new edition of the RTFO guidance is seen as a change to a known page; the
change note is put near the top of the text.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, govuk_candidate, govuk_rows, govuk_text

INSTITUTION = "UK Department for Transport (fuel mandates)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

ORG = "department-for-transport"
FETCH = 300
MAX_ITEMS = 25

_FUEL_RULE = re.compile(
    r"\bRTFO\b|renewable transport fuels?|sustainable aviation fuels?|\bSAF\b|"
    r"low carbon fuels?|development fuels?|recycled carbon fuels?|biofuels?|"
    r"maritime fuel|marine fuel|motor fuels?|fuel quality|\bE10\b|\bE5\b|"
    r"petrol\b.*\b(?:regulat|standard|composition)|greenhouse gas emissions? .*fuels?|"
    r"fuel (?:suppliers?|obligation|mandate|regulation)", re.I)
_NOISE = re.compile(
    r"statistic|feasibility study|business implementation study|funding|million|"
    r"winning projects|competition|advanced fuels fund|privacy notice|"
    r"alternative fuels? infrastructure|chargepoint|fuel duty", re.I)

_DESCRIPTIONS: dict[str, str] = {}


def discover(session):
    listing, rows = govuk_rows(session, ORG, FETCH)
    found: dict[str, Candidate] = {}
    for row in rows:
        description = clean(row.get("description"))
        c = govuk_candidate("oil-dft", row)
        if c is None or _NOISE.search(c.title) or not _FUEL_RULE.search(f"{c.title} {description}"):
            continue
        _DESCRIPTIONS[c.source_id] = description
        found.setdefault(c.source_id, c)
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun("No fuel-mandate item among the most recently updated DfT policy pages",
                       seen=len(rows))
    return listing, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate, _DESCRIPTIONS.get(candidate.source_id, ""))
