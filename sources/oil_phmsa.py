"""US PHMSA — rules for crude-oil and refined-product pipelines.

Discovery: the Federal Register API, documents of the Pipeline and Hazardous
Materials Safety Administration whose text names hazardous-liquid pipelines,
crude oil or petroleum. PHMSA's 49 CFR Part 195 is the federal rulebook for
the pipelines that carry crude and products: integrity management, repair
criteria, valves, breakout tanks, and the conditions for moving crude by
rail. The text is read from govinfo.gov (see metals_agri_common).

Kept: rules, proposed rules and policy notices whose title names hazardous
liquids, liquid pipelines, breakout tanks, crude oil, petroleum or gasoline.
Dropped: advisory-committee meetings, workshops, information collections,
special permits for single operators, petitions of single companies,
consensus-standard updates and corrections. Gas-only and LNG rules belong to
the gas monitor and are not read.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.commodities_common_us import FR_LISTING, fr_collect, older_claims
from sources.metals_agri_common import fedreg_text
from sources.oil_common import REGION  # noqa: F401

INSTITUTION = "US PHMSA (Federal Register, liquids pipelines)"
DOCUMENT_TYPE = "REGULATOR"

AGENCIES = ["pipeline-and-hazardous-materials-safety-administration"]
READS = ({"agencies": AGENCIES,
          "term": '"hazardous liquid" | "crude oil" | petroleum',
          "type": ["RULE", "PRORULE", "NOTICE"]},)

_SUBJECT = re.compile(
    r"\b(hazardous liquids?|liquid pipelines?|breakout tanks?|crude(?: oil)?|petroleum|"
    r"gasoline|part 195)\b", re.I)
_ROUTINE = re.compile(
    r"\b(meetings?|advisory committees?|workshops?|information collection|special permits?|"
    r"standards update|corrections?|petition|grants?|awards?|extension of comment|"
    r"response plans)\b", re.I)


def _wanted(title: str, item: dict | None = None) -> bool:
    return bool(_SUBJECT.search(title)) and not _ROUTINE.search(title)


def discover(session):
    found, seen = fr_collect(session, "oil-phmsa", READS, _wanted,
                             older_claims(session, AGENCIES))
    if not found:
        raise QuietRun("No liquids-pipeline rule among the newest PHMSA documents", seen=seen)
    return FR_LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    return fedreg_text(session, candidate)
