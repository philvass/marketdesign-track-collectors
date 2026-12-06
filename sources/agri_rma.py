"""USDA Risk Management Agency — crop-insurance bulletins.

Discovery: the two bulletin listings on rma.usda.gov (server-rendered Drupal
views; robots.txt restricts only the site search):

  * Manager's Bulletins (MGR-yy-nnn), the Administrator's decisions;
  * Product Management Bulletins (PM-yy-nnn), which announce every change to
    a crop-insurance policy, endorsement or coverage option for the coming
    crop year.

Federal crop insurance is changed far more often by bulletin than by rule:
the Federal Register (agri_fedreg) carries the Common Crop Insurance
Regulations, and these bulletins carry the policy changes, new coverage
options, premium terms and reinsurance decisions made under them.

Kept: bulletins that change a policy, provisions, an endorsement, a coverage
option, premium subsidy or the reinsurance agreement. Dropped as routine:
harvest and projected prices, rainfall-index values, county loss triggers,
emergency loss-adjustment procedures for a storm or freeze, county programme
expansions and deletions, interest deferrals; and bulletins only about a
speciality crop (apples, shellfish, popcorn, dry beans).

The listings carry no date; it is on the bulletin page, so the publication
date is set when the bulletin is fetched (DATE_REFINED_ON_FETCH).
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.agri_common import REGION  # noqa: F401
from sources.commodities_common_us import AGRI_BULK, AGRI_NOT_BULK

INSTITUTION = "USDA Risk Management Agency (bulletins)"
DOCUMENT_TYPE = "REGULATOR"
DATE_REFINED_ON_FETCH = True

BASE = "https://www.rma.usda.gov"
LISTINGS = (f"{BASE}/policy-procedure/bulletins-memos/managers-bulletins",
            f"{BASE}/policy-procedure/bulletins-memos/product-management-bulletins")
_HREF = re.compile(r"/bulletins-memos/(?:managers-bulletin|product-management-bulletin)/[^/?#]+$")
_NUMBER = re.compile(r"^((?:MGR|PM)-\d{2}-\d{3}(?:\.\d+)?)\s*:", re.I)

_CHANGE = re.compile(
    r"\b(polic(?:y|ies)|provisions|endorsements?|coverage|options?|premium\w*|subsid\w+|"
    r"prevented planting|reinsurance|insurance plans?|pilot|program changes|"
    r"margin protection|revenue protection|area risk|livestock|dairy)\b", re.I)
_ROUTINE = re.compile(
    r"\b(harvest prices?|projected prices?|price discovery|grid indices|index intervals?|"
    r"loss triggers?|emergency procedures|county crop program|expansions? and deletions?|"
    r"interest charges|smoke|final (?:county )?(?:yields?|revenues?)|actuarial|"
    r"price premium|price factors?|deadline|data submission)\b", re.I)


def _wanted(title: str) -> bool:
    if _ROUTINE.search(title) or not _CHANGE.search(title):
        return False
    return bool(AGRI_BULK.search(title)) or not AGRI_NOT_BULK.search(title)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    for n, listing in enumerate(LISTINGS):
        try:
            r = get_with_retry(session, listing, timeout=45, params={"items_per_page": 25})
        except CollectorError:
            if n == 0:
                raise
            continue
        for a in BeautifulSoup(r.text, "html.parser").find_all("a", href=_HREF):
            title = " ".join(a.get_text(" ", strip=True).split())
            m = _NUMBER.match(title)
            if not m:
                continue
            seen += 1
            sid = f"agri-rma-{slugify(m.group(1))}"
            if _wanted(title):
                found.setdefault(sid, Candidate(sid, title, None, urljoin(BASE, a["href"])))
    if not seen:
        raise UpstreamUnavailable("RMA bulletin listings carried no numbered bulletins "
                                  "(layout may have changed)")
    if not found:
        raise QuietRun("No policy change among the newest RMA bulletins", seen=seen)
    return " + ".join(LISTINGS), list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not _wanted(candidate.title)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup
    stamp = main.find("time", datetime=True)
    if stamp:
        try:
            candidate.publication_date = datetime.fromisoformat(
                stamp["datetime"].replace("Z", "+00:00")).date().isoformat()
        except ValueError:
            pass
    text = html_to_text(main)
    # <main> repeats the section menu before the bulletin; the bulletin starts at its number.
    cut = text.find(candidate.title.split(":")[0])
    return (text[cut:] if cut > 0 else text)[:MAX_CONTENT_CHARS]
