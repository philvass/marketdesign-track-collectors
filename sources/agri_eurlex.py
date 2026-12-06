"""EUR-Lex — EU acts on agricultural markets as published in the Official
Journal.

Discovery: the Publications Office SPARQL endpoint (CELLAR), as in
sources/eur_lex.py. Acts are selected by EUR-Lex directory code — agriculture
(03), the customs tariff and its quotas (02.30) and commercial policy
including safeguards (11.60) — and, in a second pass, by words in the title,
then narrowed by the shared agriculture title filter.

What this carries: tariff quotas and their management, representative prices
and import duties (cereals, sugar, poultry, eggs), exceptional market support
measures, intervention and private storage, safeguards on farm products, CAP
basic-act amendments, and acts under the deforestation regulation (cocoa,
coffee, soy, palm oil, cattle).

Directory 03 is mostly something else: feed-additive authorisations,
pesticide approvals and residue levels, and weekly amendments to the animal
disease lists, many of which name poultry or pigmeat. The shared noise list
drops most; the regulation numbers below drop the disease-list and
third-country-list amendments that it cannot recognise by subject.
"""
from __future__ import annotations

import re

from core import Candidate, QuietRun
from sources.agri_common import REGION, title_in_scope  # noqa: F401
from sources.metals_agri_common import cellar_acts, cellar_text

INSTITUTION = "EUR-Lex (agriculture)"
DOCUMENT_TYPE = "REGULATOR"

DIRECTORY_CODES = ("03", "0230", "1160")
TITLE_WORDS = ("tariff quota", "deforestation", "import duties", "cereals", "sugar",
               "market support measures")
_NOT_MARKET = re.compile(
    r"^corrigendum\b|2021/404|2021/405|2023/594|2023/2447|emergency measures|"
    r"authorisation of|renewal of the authorisation|placing on the market|"
    r"genetically modified|clearance of accounts|excluding from european union financing|"
    r"official controls|animal by-products|veterinary|lists? of third countries", re.I)


def is_out_of_scope(candidate: Candidate) -> bool:
    return bool(_NOT_MARKET.search(candidate.title)) or not title_in_scope(candidate.title)


def discover(session):
    listing, acts = cellar_acts(session, "agri-eurlex", DIRECTORY_CODES, TITLE_WORDS)
    kept = [c for c in acts if not is_out_of_scope(c)]
    if not kept:
        raise QuietRun("No agricultural-market act among the recent acts indexed in CELLAR",
                       seen=len(acts))
    return listing, kept


def fetch_content(session, candidate: Candidate) -> str:
    return cellar_text(session, candidate)
