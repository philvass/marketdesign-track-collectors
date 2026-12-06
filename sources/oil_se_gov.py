"""Swedish Government Offices, oil — the reduction obligation on petrol and
diesel, fuel taxes and emergency oil stocks (regeringen.se).

The oil counterpart of sources/se_gov.py, on the same route: the RSS feed
regeringen.se offers for the policy area "Energi" (taxonomy 1226), allowed
by robots.txt. It carries press releases, referrals for comment (remisser),
government commissions to agencies, bills, memoranda and committee reports.

The level of the reduction obligation (reduktionsplikten), the fuel act, the
emergency stockholding act and the taxation of motor fuel are decided by the
government and the Riksdag; Energimyndigheten (sources/
oil_energimyndigheten.py) supervises them. The proposals, referrals and
bills appear in this feed. A title-and-lead test keeps the fuel and oil
items; visits, press briefings and agendas are dropped by title. The feed is
not strictly in date order, so items are sorted by publication date.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, UpstreamUnavailable, get_with_retry
from sources import se_gov as _se
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, is_noise, names_oil

INSTITUTION = "Swedish Government Offices (Energy), oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

FEED = _se.FEED
MAX_ITEMS = 20

_DROP = re.compile(
    r"\breser till|\bdeltar\b|\bdeltog\b|\bbesök|pressträff|pressbriefing|pressinbjudan|"
    r"kommenterad dagordning|\btar emot\b|generaldirektör|\bny ordförande|elbil|laddinfrastruktur",
    re.I)


def discover(session):
    r = get_with_retry(session, FEED, timeout=60)
    if not r.content.strip():
        raise UpstreamUnavailable("regeringen.se energy feed returned an empty response")
    try:
        root = ET.fromstring(r.content.lstrip(b"\xef\xbb\xbf"))
    except ET.ParseError as exc:
        raise CollectorError(f"regeringen.se energy feed did not parse: {exc}")
    items = root.findall(".//item")
    if not items:
        raise CollectorError("regeringen.se energy feed carried no items: format changed")
    rows = []
    for item in items:
        guid = (item.findtext("guid") or "").strip().lower()
        link = (item.findtext("link") or "").strip()
        title = clean(item.findtext("title"))
        lead = clean(BeautifulSoup(item.findtext("description") or "", "html.parser")
                     .get_text(" ", strip=True))
        if not guid or not link or not title or _DROP.search(title) or is_noise(title):
            continue
        if not names_oil(f"{title} {lead}", "sv"):
            continue
        try:
            day = parsedate_to_datetime(item.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            day = None
        rows.append((day or "", Candidate(f"oil-se-gov-{guid}", title, day, link)))
    if not rows:
        raise QuietRun(f"No fuel or oil item among the {len(items)} items of the regeringen.se "
                       "energy feed", seen=len(items))
    rows.sort(key=lambda row: row[0], reverse=True)
    return FEED, [c for _, c in rows[:MAX_ITEMS]]


# The pages are the same whatever their subject.
fetch_content = _se.fetch_content
