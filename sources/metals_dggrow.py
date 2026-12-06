"""European Commission DG GROW — critical raw materials, steel and metals.

Discovery: the news listing of single-market-economy.ec.europa.eu (Europa
CMS, server rendered; robots.txt restricts only CMS internals). DG GROW is
the department responsible for the Critical Raw Materials Act (strategic
projects, the joint purchasing platform, raw-materials partnerships with
third countries) and for the steel and metals action plan.

The listing covers the whole single market (chemicals, tourism, standards,
space, defence), so the shared metals title filter keeps the raw-materials
and metals items and drops the rest. Items that link to the Commission press
corner are read through the press corner API.

Raw-materials decisions are infrequent: several weeks can pass without one,
which the run reports as quiet, not as a fault.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.metals_agri_common import europa_news, europa_text
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "European Commission (DG GROW)"
DOCUMENT_TYPE = "REGULATOR"

NEWS = "https://single-market-economy.ec.europa.eu/news_en"
PAGES = 6                                    # ten items a page
# Lead in ammunition and tackle is a chemicals restriction, not a metals market rule.
_NOT_METALS = re.compile(r"\blead (?:gunshot|in |fishing)|raw materials week", re.I)


def _wanted(title: str) -> bool:
    return title_in_scope(title) and not _NOT_METALS.search(title)


def discover(session):
    items = europa_news(session, NEWS, "metals-dggrow", pages=PAGES)
    kept = [c for c in items if _wanted(c.title)]
    if not kept:
        raise QuietRun("No metals item among the newest DG GROW news", seen=len(items))
    return NEWS, kept


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return europa_text(session, candidate)
