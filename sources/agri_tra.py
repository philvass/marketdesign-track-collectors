"""UK Trade Remedies Authority — duties on biodiesel and farm commodities.

Discovery: the GOV.UK search API filtered to the Trade Remedies Authority,
ordered by last public update; text from the GOV.UK content API (the same
interface as sources/oil_ofsi.py and sources/agri_rpa.py).

The TRA investigates dumping and subsidy and recommends the United Kingdom's
anti-dumping and countervailing duties. Most cases are steel, aluminium and
chemicals, which the metals monitor reads. The farm-commodity cases are the
biodiesel and HVO measures (Indonesia, Argentina, China, United States),
which set the price of vegetable-oil feedstock into UK blending, and any
case on fertiliser, sugar, grain or meat. A title or description must name
an in-scope commodity and a trade instrument; a few items a year.
"""
from __future__ import annotations

from core import Candidate, QuietRun, slugify
from sources.agri_common import REGION  # noqa: F401
from sources.agri_common_eu import GOVUK, GOVUK_SEARCH, govuk_rows, govuk_text, rule_in_scope

INSTITUTION = "UK Trade Remedies Authority"
DOCUMENT_TYPE = "REGULATOR"

ORG = "trade-remedies-authority"
_SKIP_FORMATS = {"organisation", "corporate_report", "transparency", "foi_release", "form",
                 "statistics", "official_statistics", "about", "corporate_information"}

_DESCRIPTIONS: dict[str, str] = {}


def discover(session):
    rows = govuk_rows(session, ORG, count=100)
    found: dict[str, Candidate] = {}
    for row in rows:
        if row["format"] in _SKIP_FORMATS or not rule_in_scope(row["title"], row["description"]):
            continue
        sid = f"agri-tra-{slugify(row['link'].rstrip('/').split('/')[-1])}"
        _DESCRIPTIONS[sid] = row["description"]
        found.setdefault(sid, Candidate(sid, row["title"], row["date"], f"{GOVUK}{row['link']}"))
    if not found:
        raise QuietRun("No farm-commodity case among the most recently updated TRA pages",
                       seen=len(rows))
    return f"{GOVUK_SEARCH}?filter_organisations={ORG}", list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not rule_in_scope(candidate.title, _DESCRIPTIONS.get(candidate.source_id, ""))


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate.url, candidate.title,
                      _DESCRIPTIONS.get(candidate.source_id, ""))
