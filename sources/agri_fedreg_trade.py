"""US Federal Register — trade actions and biofuel rules on farm commodities
that agri_fedreg does not read.

agri_fedreg reads the USDA programme agencies (AMS, FSA, CCC, RMA, FAS) and
the Trade Representative's tariff-rate-quota notices. Four other reads of the
same API (federalregister.gov/api/v1) carry rules that move grain, sugar,
dairy, meat, fertiliser and biofuel-feedstock markets:

  1. the US Trade Representative: Section 301 actions and determinations
     that put duties on, or lift them from, farm commodities (sugar and
     ethanol in the Brazil action, the China purchase commitments);
  2. the International Trade Administration: anti-dumping and countervailing
     duty orders, final determinations, new investigations and suspension
     agreements on farm commodities and fertiliser (sugar from Mexico,
     phosphate fertilisers from Morocco and Russia), by the same test as
     metals_ita, which drops the casework on single exporters;
  3. the Department of Agriculture's own offices outside the programme
     agencies (the Secretary's office, Energy and Environment): biofuel
     feedstock guidelines and department-wide commodity rules;
  4. the Treasury and the Internal Revenue Service on the clean fuel
     production credit (section 45Z), which sets the value of soybean oil,
     corn ethanol and other feedstocks in fuel.

Bulk commodities only: a title that is only about wine, spirits, fruit,
vegetables, fish or tobacco is dropped. Presidential proclamations are read
from the White House (agri_whitehouse). A document another adapter already
yields is left to it: see commodities_common_us.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.agri_common import REGION  # noqa: F401
from sources.commodities_common_us import (AGRI_BULK, FR_LISTING, agri_bulk_title, fr_collect,
                                           fr_slugs, older_claims)
from sources.metals_agri_common import fedreg_text
from sources.metals_common import title_in_scope as metals_title
from sources.metals_ita import remedy_notice

INSTITUTION = "US Federal Register (agriculture: USTR, Commerce trade remedies, USDA offices, Treasury)"
DOCUMENT_TYPE = "REGULATOR"

_USTR = "trade-representative-office-of-united-states"
_ITA = "international-trade-administration"
_USDA = "agriculture-department"
_FARM_TERMS = ("sugar | fertilizer | fertilizers | phosphate | urea | potash | soybean | "
               "biodiesel | ethanol | wheat | corn | dairy | cotton | beef")
READS = (
    {"agencies": [_USTR], "type": ["RULE", "PRORULE", "NOTICE"]},
    {"agencies": [_ITA], "term": _FARM_TERMS, "type": ["RULE", "PRORULE", "NOTICE"]},
    {"agencies": [_USDA], "term": _FARM_TERMS, "type": ["RULE", "PRORULE"]},
    {"agencies": ["treasury-department"], "type": ["RULE", "PRORULE", "NOTICE"],
     "term": '"clean fuel production credit" | "45Z"'},
)

# USDA agencies whose rules are about food safety, nutrition, plant and animal
# health, forests or rural lending, not commodity markets.
_NOT_MARKET = {"animal-and-plant-health-inspection-service", "food-safety-and-inspection-service",
               "food-and-nutrition-service", "forest-service", "us-codex-office",
               "rural-housing-service", "rural-utilities-service",
               "natural-resources-conservation-service"}
_CLEAN_FUEL = re.compile(r"clean fuel production credit|\b45Z\b", re.I)
_ROUTINE = re.compile(
    r"\b(information collection|hearing|meetings?|advisory committee|corrections?|"
    r"extension of comment|request for nominations|determination of nonregulated)\b", re.I)


def _wanted(title: str, item: dict | None = None) -> bool:
    slugs = fr_slugs(item or {})
    if _ROUTINE.search(title) or metals_title(title):
        return False                       # a metals title belongs to the metals adapters
    if "treasury-department" in slugs:
        return bool(_CLEAN_FUEL.search(title))
    if _ITA in slugs:
        return bool(AGRI_BULK.search(title)) and remedy_notice(title, item)
    if _USDA in slugs and slugs & _NOT_MARKET:
        return False
    return agri_bulk_title(title)


def discover(session):
    claimed = older_claims(session, [_USTR, _ITA], commerce=True)
    found, seen = fr_collect(session, "agri-frtrade", READS, _wanted, claimed)
    if not found:
        raise QuietRun("No farm-commodity trade action or biofuel rule among the newest "
                       "Federal Register documents read", seen=seen)
    return FR_LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return fedreg_text(session, candidate)
