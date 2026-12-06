"""US Commerce Department, International Trade Administration — anti-dumping
and countervailing duties on metals.

Discovery: the Federal Register API, every document of the International
Trade Administration (about a hundred every three weeks), narrowed twice.

metals_fedreg deliberately leaves this agency out, because nine in ten of
its notices are casework on single exporters: administrative reviews, sunset
reviews, scope rulings, postponements. This adapter keeps the one in ten that
changes what a whole product pays at the border:

  * a new anti-dumping or countervailing duty order, and its revocation;
  * the final determination that precedes an order, and the final
    determination that an order is being circumvented through another
    country;
  * the initiation of a new investigation (the first notice that duties on a
    product are coming);
  * suspension agreements;
  * the agency's own rules (steel and aluminium import monitoring).

and only when the shared metals title filter finds a metal in the title
(steel, aluminium, copper, tin mill products, silicon metal, magnesium...).
Preliminary results, reviews of single companies, continuations after a
sunset review, court remands, scope rulings and panel notices are dropped.

The US International Trade Commission's injury determinations are read from
its own news releases (metals_usitc): its Federal Register notices carry no
abstract and a title that does not say which phase they close.

A document that metals_fedreg already yields (an ITA notice that mentions
Section 232 or critical minerals) is left to it.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.commodities_common_us import FR_LISTING, fr_collect, older_claims
from sources.metals_agri_common import fedreg_text
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "US International Trade Administration (Federal Register, metals trade remedies)"
DOCUMENT_TYPE = "REGULATOR"

AGENCIES = ["international-trade-administration"]
READS = ({"agencies": AGENCIES, "type": ["RULE", "PRORULE", "NOTICE"]},)

# The notice changes, or opens the way to changing, the duty on a product.
MEASURE = re.compile(
    r"\b((?:antidumping|countervailing)(?: and countervailing)? duty orders?|"
    r"final (?:affirmative|negative) [\w, -]*determinations?|"
    r"final determinations? of sales at less than fair value|"
    r"initiation of (?:less[- ]than[- ]fair[- ]value|countervailing duty|antidumping duty) "
    r"investigations?|"
    r"suspension agreement|agreement suspending|suspension of (?:the )?(?:antidumping|countervailing)|"
    r"revocation of)\b", re.I)
# Case administration: one exporter, one period, or procedure.
CASEWORK = re.compile(
    r"\b(administrative reviews?|sunset reviews?|five-year|expedited|preliminary|rescission|"
    r"postponement|scope (?:ruling|inquir\w+)|new shipper|changed circumstances|"
    r"court decision|continuation of|amended final results|final results|extension of|"
    r"corrections?|panel review|opportunity to request|advance notification|"
    r"quarterly update|subsidy programs|circumvention inquir\w+)\b", re.I)


def remedy_notice(title: str, item: dict | None = None) -> bool:
    """Shared with agri_fedreg_trade: the same test on another sector's titles."""
    if CASEWORK.search(title):
        return False
    return (item or {}).get("type") in ("Rule", "Proposed Rule") or bool(MEASURE.search(title))


def _wanted(title: str, item: dict | None = None) -> bool:
    return title_in_scope(title) and remedy_notice(title, item)


def discover(session):
    found, seen = fr_collect(session, "metals-ita", READS, _wanted,
                             older_claims(session, AGENCIES, commerce=True))
    if not found:
        raise QuietRun("No duty order, final determination or new investigation on a metal "
                       "among the newest ITA notices", seen=seen)
    return FR_LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return fedreg_text(session, candidate)
