"""UK Defra — Department for Environment, Food and Rural Affairs: farm
commodity rules for Great Britain.

Discovery: the GOV.UK search API filtered to Defra and to the formats in
which the department announces or consults on a rule (press releases, news
stories, consultations and their outcomes, calls for evidence, policy papers,
statutory guidance, notices), ordered by last public update; text from the
GOV.UK content API. See sources/oil_ofsi.py for the interface.

Defra holds the UK rules this monitor follows: the forest-risk commodities
regime under the Environment Act (cocoa, coffee, soy, palm oil, cattle), the
agricultural side of tariff and trade-agreement policy, marketing standards
and contractual rules for dairy and pigs under the Agriculture Act,
fertiliser regulation and exceptional market support.

It is also the department for water, waste, flooding, wildlife, animal
disease and food labelling, and publishes dozens of pages a day, so the
department's guidance, statistics, disease notices and protected-name
registers are excluded by format, and the title and description together
must name an in-scope commodity and an instrument. Most runs are quiet.
"""
from __future__ import annotations

from core import Candidate, QuietRun, slugify
from sources.agri_common import REGION  # noqa: F401
from sources.agri_common_eu import GOVUK, GOVUK_SEARCH, govuk_rows, govuk_text, rule_in_scope

INSTITUTION = "UK Defra"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

ORG = "department-for-environment-food-rural-affairs"
_FORMATS = ["press_release", "news_story", "open_consultation", "closed_consultation",
            "consultation_outcome", "open_call_for_evidence", "closed_call_for_evidence",
            "call_for_evidence_outcome", "policy_paper", "statutory_guidance", "notice",
            "written_statement", "regulation", "impact_assessment"]

_DESCRIPTIONS: dict[str, str] = {}


def discover(session):
    rows = govuk_rows(session, ORG, count=200, filter_format=_FORMATS)
    found: dict[str, Candidate] = {}
    for row in rows:
        if not rule_in_scope(row["title"], row["description"]):
            continue
        sid = f"agri-defra-{slugify(row['link'].rstrip('/').split('/')[-1])}"
        _DESCRIPTIONS[sid] = row["description"]
        found.setdefault(sid, Candidate(sid, row["title"], row["date"], f"{GOVUK}{row['link']}"))
    if not found:
        raise QuietRun("No farm-commodity rule among the newest Defra announcements and consultations",
                       seen=len(rows))
    return f"{GOVUK_SEARCH}?filter_organisations={ORG}", list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not rule_in_scope(candidate.title, _DESCRIPTIONS.get(candidate.source_id, ""))


def fetch_content(session, candidate: Candidate) -> str:
    return govuk_text(session, candidate.url, candidate.title,
                      _DESCRIPTIONS.get(candidate.source_id, ""))
