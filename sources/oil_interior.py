"""US Department of the Interior — federal oil leasing and royalty rules.

Discovery: the Federal Register API, documents of the Bureau of Ocean Energy
Management (offshore lease sales and the national leasing programme), the
Bureau of Land Management (onshore leasing rules, fees, rentals and
royalties, the Alaska petroleum reserve and coastal plain sales) and the
Office of Natural Resources Revenue (royalty valuation) whose text names oil
or petroleum. The Federal Register is where a lease sale is legally called
and where the royalty rules are made; the text is read from govinfo.gov (see
metals_agri_common).

The shared oil title filter is not used here: it drops "oil and gas leasing"
on purpose, because on a ministry's news page that is a licensing round. This
adapter exists for exactly those items, so it has its own test. A rule or
proposed rule is kept when its title names oil, petroleum or Outer
Continental Shelf leasing. A notice is kept only when it also names a leasing
or fiscal instrument: a lease sale, a notice of sale, a call for nominations,
royalties, rentals, valuation, financial assurance.

Dropped as routine or local: information collections, reinstatements of
single terminated leases, environmental statements and resource management
plans, records of decision, penalty and fee inflation adjustments,
corrections, and seabed-mineral and renewable-energy leasing.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.commodities_common_us import FR_LISTING, fr_collect, older_claims
from sources.metals_agri_common import fedreg_text
from sources.oil_common import REGION  # noqa: F401

INSTITUTION = "US Department of the Interior (Federal Register: BOEM, BLM, ONRR)"
DOCUMENT_TYPE = "REGULATOR"

AGENCIES = ["ocean-energy-management-bureau", "land-management-bureau",
            "natural-resources-revenue-office"]
READS = ({"agencies": AGENCIES, "term": '"oil and gas" | petroleum | "crude oil"',
          "type": ["RULE", "PRORULE", "NOTICE"]},)

_SUBJECT = re.compile(
    r"\b(oil|petroleum|outer continental shelf (?:lease|leasing)|ocs (?:lease|leasing))\b", re.I)
_INSTRUMENT = re.compile(
    r"\b(lease sales?|notice of sale|leasing program|call for (?:information and )?nominations|"
    r"royalt\w+|rentals?|valuation|financial assurance|bonding|net profit share|"
    r"leasing(?! and development))\b", re.I)
_ROUTINE = re.compile(
    r"\b(information collection|reinstatement|environmental (?:impact statement|assessment)|"
    r"resource management plan|record of decision|public meetings?|advisory|"
    r"civil (?:monetary )?penalt\w+|cost recovery|oil spill|incorporated by reference|"
    r"corrections?|extension of (?:public )?comment|realty action|public land order|withdrawal|"
    r"minerals other than|renewable energy|wind|oil shale)\b", re.I)


def _wanted(title: str, item: dict | None = None) -> bool:
    if not _SUBJECT.search(title) or _ROUTINE.search(title):
        return False
    is_rule = (item or {}).get("type") in ("Rule", "Proposed Rule")
    return is_rule or bool(_INSTRUMENT.search(title))


def discover(session):
    found, seen = fr_collect(session, "oil-interior", READS, _wanted,
                             older_claims(session, AGENCIES))
    if not found:
        raise QuietRun("No leasing or royalty document among the newest Interior oil documents",
                       seen=seen)
    return FR_LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return fedreg_text(session, candidate)
