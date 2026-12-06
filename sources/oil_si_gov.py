"""Slovenian Ministry of Infrastructure and Energy, oil — the regulated
prices and margins of motor fuels, excise and stock measures.

The oil counterpart of sources/si_gov.py, on the same route: the gov.si news
feed for the ministry (organisation 4450), in Slovenian. The portal's
robots.txt forbids only its admin, resources and help paths.

Slovenia regulates the retail price of petrol, diesel and heating oil by
government decree: a model price, a capped trader margin, and from time to
time an extra measure (a change to the price formula, to the bio-component
requirement, to excise). Those decrees and the laws on aid for fuel costs
are announced here and are what this adapter keeps, together with items on
compulsory oil reserves and fuel supply.

Dropped: the weekly notice of the prices that result ("Od jutri nižje cene
bencina, dizla in kurilnega olja"), which is a price bulletin; calls for
applications; visits and conferences; road, rail and cycling items that only
mention fuel.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry, slugify
from sources import si_gov as _si
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, is_price_bulletin, names_oil

INSTITUTION = "Ministry of Infrastructure and Energy (Slovenia), oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

FEED = _si.FEED
MAX_ITEMS = 20

_NOT = re.compile(r"alternativn\w+ goriv|polniln|vodik|kolesar|pnevmatik|taksi|železni|"
                  r"javn\w+ poziv\w*|easyjet|letalsk", re.I)


def discover(session):
    r = get_with_retry(session, FEED, timeout=45)
    if not r.content.strip():
        raise UpstreamUnavailable("gov.si news feed returned an empty response")
    try:
        root = ET.fromstring(r.content)
    except ET.ParseError as exc:
        raise CollectorError(f"gov.si news feed did not parse: {exc}")
    items = root.findall(".//item")
    if not items:
        raise CollectorError("gov.si ministry feed carried no items: format changed")
    found: dict[str, Candidate] = {}
    for item in items:
        title = clean(item.findtext("title"))
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        if is_price_bulletin(title) or _NOT.search(title) or is_noise(title) \
                or not names_oil(title, "sl"):
            continue
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            when = None
        sid = f"oil-si-gov-{slugify(link.rstrip('/').split('/')[-1])}"
        found.setdefault(sid, Candidate(sid, title, when, link))
        if len(found) >= MAX_ITEMS:
            break
    if not found:
        raise QuietRun(f"No fuel rule among the {len(items)} items of the Slovenian ministry feed",
                       seen=len(items))
    return FEED, list(found.values())


# The article pages are the same whatever their subject.
fetch_content = _si.fetch_content
