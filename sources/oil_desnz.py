"""UK DESNZ, oil — compulsory oil stocking, downstream fuel resilience, road
fuel and heating oil market rules, North Sea licensing policy.

The oil counterpart of sources/desnz.py and sources/gas_desnz.py, on the same
route: the GOV.UK search API filtered to the department and to the document
types in which policy is made, ordered by last public update; text from the
GOV.UK content API with the first PDF attachment. robots.txt leaves /api
open.

The department holds the UK's oil-stocking obligation (the directions to
obligated suppliers and the stocking guidance), the downstream oil resilience
and refinery measures, the road-fuel price transparency scheme, the heating
oil reforms that followed the CMA study, and the policy on new North Sea
licences that the North Sea Transition Authority then administers. Its
offshore environment unit (OPRED) publishes environmental permits, incident
reporting and decommissioning guidance on the same pages; those are
environmental and safety items and are dropped, as are statistics, fuel
poverty, wind farm consents and carbon storage.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, govuk_candidate, govuk_rows, govuk_text

INSTITUTION = "Department for Energy Security and Net Zero (DESNZ), oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

ORG = "department-for-energy-security-and-net-zero"
FETCH = 300
MAX_ITEMS = 25

_OIL = re.compile(
    r"oil stock|stocking obligation|compulsory stock|emergency oil|oil security|"
    r"downstream oil|fuel resilience|fuel supply|refiner(?:y|ies)|refining|"
    r"petrol|diesel|road fuels?|motor fuels?|fuel finder|forecourt|heating oil|kerosene|"
    r"petroleum|crude oil|\boil and gas\b|north sea|offshore (?:oil|petroleum)|"
    r"licensing round|oil and gas licen|energy profits levy|price cap on .*oil", re.I)
_NOISE = re.compile(
    r"statistic|fuel poverty|solid fuel|heat pump|wind farm|offshore wind|carbon (?:dioxide )?storage|"
    r"environmental|\bOPRED\b|\bOSPAR\b|\bEEMS\b|incident report|inspection|decommissioning|"
    r"strategic environmental assessment|\bSEA\b|appropriate assessment|"
    r"development consent|post-consent|safety zone|privacy notice|hydrogen|"
    r"oil and gas authority: (?:board|framework)|price data|weekly road fuel prices|"
    r"successful projects|competition|workers|jobs\b|skills", re.I)

_DESCRIPTIONS: dict[str, str] = {}


def discover(session):
    listing, rows = govuk_rows(session, ORG, FETCH)
    found: dict[str, Candidate] = {}
    for row in rows:
        description = clean(row.get("description"))
        c = govuk_candidate("oil-desnz", row)
        if c is None or _NOISE.search(c.title) or not _OIL.search(f"{c.title} {description}"):
            continue
        _DESCRIPTIONS[c.source_id] = description
        found.setdefault(c.source_id, c)
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun("No oil item among the most recently updated DESNZ policy pages",
                       seen=len(rows))
    return listing, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate, _DESCRIPTIONS.get(candidate.source_id, ""))
