"""European Commission DG ENV — the EU deforestation regulation (EUDR).

Discovery: the news listing of environment.ec.europa.eu (Europa CMS, server
rendered), read with the shared Commission reader. DG ENV owns Regulation
(EU) 2023/1115: the due-diligence rules for cocoa, coffee, soy, palm oil and
cattle placed on or exported from the EU market, the country benchmarking,
the information system, the application dates and their postponements, the
guidance and the simplification proposals.

The department's news is otherwise water, waste, chemicals, nature and LIFE
project stories, so only titles that name deforestation or the regulation are
kept (a commodity word alone is not enough: the listing carries project
stories about coffee and forests). A quiet source: weeks pass without an item,
and the ones that come move the cocoa, coffee, soy and palm-oil trade.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.agri_common import REGION  # noqa: F401
from sources.agri_common_eu import excluded
from sources.metals_agri_common import europa_news, europa_text

INSTITUTION = "European Commission (DG ENV)"
DOCUMENT_TYPE = "REGULATOR"

NEWS = "https://environment.ec.europa.eu/news_en"
PAGES = 3                                    # new items arrive on the first page

_EUDR = re.compile(
    r"\b(deforestation|eudr|forest[- ]risk|deforestation-free|country benchmarking)\b", re.I)


def _keep(title: str) -> bool:
    return bool(_EUDR.search(title)) and not excluded(title)


def discover(session):
    items = europa_news(session, NEWS, "agri-dgenv", pages=PAGES)
    kept = [c for c in items if _keep(c.title)]
    if not kept:
        raise QuietRun("No deforestation-regulation item among the newest DG ENV news", seen=len(items))
    return NEWS, kept


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _keep(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    return europa_text(session, candidate)
