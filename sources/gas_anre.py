"""ANRE, gas — the Romanian regulator, the gas counterpart of sources/anre.py.

Discovery: two category feeds of the regulator's WordPress site.

1. Documente de discuție / Gaze naturale, the sibling of the feed
   sources/anre.py reads: the draft orders ANRE puts to public consultation
   for gas (tariff methodologies and third-party access, the discounts,
   multipliers and seasonal factors of the transmission tariff, the rules of
   the centralised gas markets, the network code, the measurement and supply
   regulations, authorisation rules).
2. Comunicări publice, press releases and announcements, kept when the post
   is filed under "Gaze naturale" or its title names gas.

The feeds carry the full text of each post, so no article page is fetched;
the documents attached to a post are listed by name and address at the end
of the record but not downloaded. A post filed under both gas and electricity
is read by both adapters under different ids.

Dropped: examination notices for installers, complaint-handling procedures,
weekly settlement figures and the withdrawal of individual licences.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_east import names_gas, is_routine

INSTITUTION = "ANRE (Romania)"
DOCUMENT_TYPE = "REGULATOR"

FEEDS = ("https://anre.ro/category/documente-de-discutie/gaze-naturale/feed/",
         "https://anre.ro/category/comunicari-publice/feed/")
MAX_ITEMS = 20
_NS = {"content": "http://purl.org/rss/1.0/modules/content/"}
_GAS_CATEGORY = "gaze naturale"

_BODY: dict[str, str] = {}


def _text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    docs = []
    for a in soup.find_all("a", href=True):
        if re.search(r"\.(pdf|docx?|xlsx?|zip)(\?|$)", a["href"], re.I):
            docs.append(f"- {' '.join(a.get_text(' ', strip=True).split())}: {a['href']}")
    text = html_to_text(soup)
    if docs:
        text += "\n\nDocumente atașate (attached documents, not downloaded):\n" + "\n".join(docs)
    return text


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    seen_items = 0
    for feed in FEEDS:
        try:
            r = get_with_retry(session, feed, timeout=45)
            root = ET.fromstring(r.content)
        except (CollectorError, ET.ParseError) as exc:
            errors.append(f"{feed}: {exc}")
            continue
        for item in root.findall(".//item"):
            seen_items += 1
            title = " ".join((item.findtext("title") or "").split())
            link = (item.findtext("link") or "").strip()
            post = re.search(r"[?&]p=(\d+)", item.findtext("guid") or "")
            if not title or not link or not post:
                continue
            cats = {(c.text or "").strip().lower() for c in item.findall("category")}
            if _GAS_CATEGORY not in cats and not names_gas("ro", title):
                continue
            if is_routine("ro", title):
                continue
            try:
                when = parsedate_to_datetime(item.findtext("pubDate") or "").date().isoformat()
            except (TypeError, ValueError):
                when = None
            sid = f"gas-anre-{post.group(1)}"
            if sid in found:
                continue
            _BODY[sid] = _text(item.findtext("content:encoded", default="", namespaces=_NS)
                               or item.findtext("description") or "")
            found[sid] = Candidate(sid, title, when, link)
    if not seen_items:
        if errors and all("GET failed" in e for e in errors):
            raise UpstreamUnavailable("ANRE feeds unreachable: " + " | ".join(errors)[:300])
        raise CollectorError("ANRE feeds carried no items: format changed. "
                             + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No gas item in the ANRE feeds this run", seen=seen_items)
    items = sorted(found.values(), key=lambda c: c.publication_date or "", reverse=True)
    return " + ".join(FEEDS), items[:MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    body = _BODY.get(candidate.source_id, "").strip()
    text = f"{candidate.title}\n\n{body}"
    if len(body) < 100:
        # A post that is only a title and an attachment: read the page itself.
        r = get_with_retry(session, candidate.url, timeout=45)
        soup = BeautifulSoup(r.text, "html.parser")
        main = soup.select_one("article") or soup.select_one("main") or soup
        text = f"{candidate.title}\n\n{_text(str(main))}"
    if len(text) < 200:
        raise CollectorError(f"ANRE post yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
