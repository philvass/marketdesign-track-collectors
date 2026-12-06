"""EUR-Lex — EU acts on metals as published in the Official Journal.

Discovery: the Publications Office SPARQL endpoint (CELLAR), as in
sources/eur_lex.py. Acts are selected by EUR-Lex directory code — commercial
policy including trade protection (11.60), industrial policy (13.10, 13.20)
and the customs tariff (02.30) — and, in a second pass, by words in the
title, then narrowed to metals by the shared title filter.

What this carries: definitive and provisional anti-dumping and anti-subsidy
duties on steel, aluminium, copper and silicon products, the steel safeguard
and its amendments, registration of imports, Critical Raw Materials Act
decisions (strategic projects), CBAM implementing acts and conflict-minerals
acts. Corrigenda are left out: they correct a text already collected.

CELLAR indexes acts some days after the Official Journal, so this source runs
behind the DG TRADE announcement of the same measure. The REGULATOR window of
14 days absorbs that; no wider window is declared.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.metals_agri_common import cellar_acts, cellar_text
from sources.metals_common import REGION, title_in_scope  # noqa: F401

INSTITUTION = "EUR-Lex (metals)"
DOCUMENT_TYPE = "REGULATOR"

DIRECTORY_CODES = ("1160", "1310", "1320", "0230")
TITLE_WORDS = ("steel", "aluminium", "critical raw material", "carbon border adjustment",
               "copper", "nickel", "silicon", "conflict")
_CORRIGENDUM = re.compile(r"^corrigendum\b", re.I)


def is_out_of_scope(candidate: Candidate) -> bool:
    return bool(_CORRIGENDUM.search(candidate.title)) or not title_in_scope(candidate.title)


def discover(session):
    listing, acts = cellar_acts(session, "metals-eurlex", DIRECTORY_CODES, TITLE_WORDS)
    kept = [c for c in acts if not is_out_of_scope(c)]
    if not kept:
        raise QuietRun("No metals act among the recent acts indexed in CELLAR", seen=len(acts))
    return listing, kept


def fetch_content(session, candidate: Candidate) -> str:
    return cellar_text(session, candidate)
