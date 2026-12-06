"""Dutch government, gas — the ministry responsible for energy, on
rijksoverheid.nl; the gas counterpart of sources/nl_gov.py.

Discovery: the same two plain routes sources/nl_gov.py reads, with a gas
test in place of the electricity one.

1. The news sitemap, /news/sitemap.xml: every government news release of the
   last two days with its title and publication time, all ministries.
2. The ministry's own page, which shows its three newest releases.

The ministry makes the Dutch gas security-of-supply rules: the filling
targets and filling obligation for the gas storages (and the role of EBN in
meeting them), the gas protection and recovery plan, the closure of the
Groningen field and the rules for the small fields, LNG import capacity, the
gas chapters of the Energiewet, the green-gas blending obligation.

Both routes reach back two days only, so this source depends on the daily
run and most runs are quiet. Items about earthquake damage and the
reinforcement of houses in Groningen are not market rules and are dropped.

Not read: internetconsultatie.nl (its robots.txt disallows undeclared
agents), and the news archive, which is drawn by scripts.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_north import is_local_noise

INSTITUTION = "Dutch Ministry of Economic Affairs and Climate (EZK/KGG)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = "https://www.rijksoverheid.nl"
NEWS_SITEMAP = f"{BASE}/news/sitemap.xml"
MINISTRY = f"{BASE}/ministeries/ministerie-van-economische-zaken-en-klimaat"
MAX_ITEMS = 15

_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9",
       "news": "http://www.google.com/schemas/sitemap-news/0.9"}
_ARTICLE = re.compile(r"/actueel/nieuws/(\d{4})/(\d{2})/(\d{2})/([^/?#\"\\]+)")
# Dutch has many words that start with "gast" (guest), so the gas compounds
# are listed rather than matched by stem.
GAS_NL = re.compile(
    r"\baardgas\w*|\bgas\b|\bgas(opslag|opslagen|berging|voorraad|voorraden|winning|veld|velden|"
    r"markt|net|netten|netwerk|prijs|prijzen|levering|leverancier|leveranciers|leveringszekerheid|"
    r"import|invoer|crisis|wet|besluit|transport|infrastructuur|terminal|handel|verbruik|"
    r"gebruik|productie|unie|vulling)\w*|\bLNG\b|\bgroen gas\b|vulgraad|vuldoel\w*|vulverplichting|"
    r"Groningenveld|bescherm- en herstelplan|bijmengverplichting|\bGasunie\b|\bEBN\b", re.I)
_NOT_GAS = re.compile(r"broeikasgas\w*|gasvormig|lachgas|traangas|gas geven|gas terug", re.I)


def wanted(title: str) -> bool:
    return bool(GAS_NL.search(_NOT_GAS.sub(" ", title or ""))) and not is_local_noise(title or "")


def _candidate(match: re.Match, title: str, when: str | None = None) -> Candidate:
    y, m, d, slug = match.groups()
    return Candidate(f"gas-nl-gov-{y}{m}{d}-{slugify(slug)}", " ".join(title.split()),
                     (when or f"{y}-{m}-{d}")[:10], f"{BASE}{match.group(0)}")


def discover(session):
    found: dict[str, Candidate] = {}
    listed = 0
    errors = []

    try:
        r = get_with_retry(session, NEWS_SITEMAP, timeout=45)
        root = ET.fromstring(r.content)
        for url in root.findall("sm:url", _NS):
            m = _ARTICLE.search(url.findtext("sm:loc", "", _NS))
            title = url.findtext("news:news/news:title", "", _NS)
            if not m or not title.strip():
                continue
            listed += 1
            if wanted(title):
                c = _candidate(m, title, url.findtext("news:news/news:publication_date", "", _NS) or None)
                found.setdefault(c.source_id, c)
    except (CollectorError, ET.ParseError) as exc:
        errors.append(f"news sitemap: {exc}")

    try:
        r = get_with_retry(session, MINISTRY, timeout=45)
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            m = _ARTICLE.search(a["href"])
            if not m:
                continue
            listed += 1
            head = a.find(["h2", "h3", "h4"])
            title = (head or a).get_text(" ", strip=True)
            if title and wanted(title):
                c = _candidate(m, title)
                found.setdefault(c.source_id, c)
    except CollectorError as exc:
        errors.append(f"ministry page: {exc}")

    if not listed:
        raise CollectorError("rijksoverheid.nl listed no news on either route: format changed. "
                             + " | ".join(errors)[:300])
    if not found:
        raise QuietRun(f"No gas item among {listed} current Dutch government releases", seen=listed)
    return f"{NEWS_SITEMAP} + {MINISTRY}", list(found.values())[:MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
        tag.decompose()
    text = html_to_text(soup.select_one("main") or soup).strip()
    if len(text) < 200:
        raise CollectorError(f"rijksoverheid.nl article yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
