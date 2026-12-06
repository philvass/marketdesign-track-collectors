"""Canada Energy Regulator — cross-border gas pipelines, tolls and export licences.

Canada is the other half of the North American gas market: it is the largest
source of US gas imports, and the pipelines that carry it (NGTL, Westcoast,
Alliance, Foothills, TC's Canadian Mainline) are regulated federally by the
Canada Energy Regulator (CER). The CER sets their tolls and tariffs, licenses
gas and LNG exports, and writes the regulations and filing requirements they
work under. It is read in the US gas monitor because those decisions move
the same market, and there is no separate Canadian one.

Discovery: the CER's "What's New" page, one server-rendered list of
everything the regulator posts, each line with its date. robots.txt allows
it. Most of the list is not a rule: statistics, market snapshots, job
postings, audit reports, inspection orders and penalties against one
company, electricity permits and oil pipelines. A line is kept when it names a rule-level
subject (tolls and tariffs, export licences, regulations, the regulatory
framework, filing requirements, a consultation) and none of those.

News releases are published on canada.ca, which this adapter also reads
(its robots.txt allows a general client); everything else is on
cer-rec.gc.ca. Decisions themselves are in REGDOCS, a search application,
which is not read: the monitor gets them when the CER announces them.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, get_with_retry, html_to_text, slugify,
                  MAX_CONTENT_CHARS)
from sources.gas_us_common import REGION, is_us_noise  # noqa: F401

INSTITUTION = "Canada Energy Regulator (CER)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.cer-rec.gc.ca"
LISTING = f"{BASE}/en/about/news-room/whats-new/index.html"
PREFIX = "gas-us-cer"
_HOSTS = ("https://www.cer-rec.gc.ca/", "https://www.canada.ca/")

_DATE = re.compile(r"\[(20\d{2}-\d{2}-\d{2})\]")
_LABEL = re.compile(r"^(news release|news|feature articles?|correspondence)\s*-\s*", re.I)
_RULE = re.compile(
    r"\btolls?\b|\btariffs?\b|export licen[cs]e|import licen[cs]e|\blng\b|natural gas|"
    r"\bgas\b|regulations?\b|regulatory framework|filing manual|filing requirements?|"
    r"guidance|process guide|we want your input|consultation|seeking (comments|feedback)|"
    r"streamlin\w+|abandonment (cost|funding)|\bngtl\b|westcoast|alliance pipeline|foothills", re.I)
_NOT_RULE = re.compile(
    r"statistics|market snapshot|career|audit report|inspection officer order|warning letter|"
    r"monetary penalt|\bamp\b|feature articles?|spotlight|workshop|memorandum of understanding|"
    r"\bmou\b|electricity|power pool|crude oil|by rail|refined petroleum|propane|"
    r"board of directors|portal|dig safe|wildfire|energy outlook|energy future|"
    r"consultation and accommodation report|investigation report|csa |"
    # oil lines: their tolls belong to the oil monitor
    r"trans mountain|trans-northern|keystone|oil pipeline", re.I)


def discover(session):
    r = get_with_retry(session, LISTING, timeout=60)
    r.encoding = "utf-8"                 # the server names no charset; the page is UTF-8
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    seen = 0
    for li in (soup.find("main") or soup).find_all("li"):
        a = li.find("a", href=True)
        m = _DATE.search(li.get_text(" ", strip=True))
        if not a or not m:
            continue
        seen += 1
        raw = " ".join(a.get_text(" ", strip=True).split())
        if _NOT_RULE.search(raw) or is_us_noise(raw) or not _RULE.search(raw):
            continue
        url = urljoin(BASE, a["href"]).split("#")[0]
        if not url.startswith(_HOSTS):
            continue
        title = _LABEL.sub("", raw)
        tail = url.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")
        if tail == "index":
            tail = url.rstrip("/").rsplit("/", 2)[-2]
        # A standing page (the regulatory framework plan) is announced again
        # each time it changes: the day is part of the id.
        sid = f"{PREFIX}-{slugify(tail, 60)}-{m.group(1)}"
        found.setdefault(sid, Candidate(sid, f"CER: {title}"[:300], m.group(1), url))
    if not seen:
        raise CollectorError("CER What's New page listed no dated item: layout may have changed")
    if not found:
        raise QuietRun("No gas toll, licence or regulatory item among the CER's newest postings",
                       seen=seen)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=60)
    if "charset" not in (r.headers.get("content-type") or "").lower():
        r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup.find("article") or soup
    for extra in main.select(".pagedetails, .gc-prtts, #wb-dtmd, .wb-share"):
        extra.decompose()
    return html_to_text(main)[:MAX_CONTENT_CHARS]
