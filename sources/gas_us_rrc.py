"""Railroad Commission of Texas — gas utility and pipeline rules.

Texas produces and moves more gas than any other state, and its gas
regulator is not the utility commission but the Railroad Commission (RRC):
it sets the rules for gas utilities and intrastate pipelines (16 Texas
Administrative Code chapter 7, Gas Services), for pipeline safety (chapter
8), and, since Winter Storm Uri, for the designation and weatherisation of
gas facilities that supply power plants (chapter 3, sections 3.65 and 3.66).

Discovery: the commission's own "Proposed Rules" page, a server-rendered
table with one entry per rulemaking, grouped by chapter. Each entry gives the
day the commissioners approved the proposal, with the proposal as a PDF, and
later the day they adopted it. rrc.texas.gov serves an empty robots.txt and
answers a plain client. (The Texas Register, where the same proposals are
published, is behind a CAPTCHA and is not read; see `texas-register`.)

Kept: every entry of chapters 7 and 8, and the chapter 3 entries whose title
is about gas supply rather than drilling (critical infrastructure, weather
preparedness, gas pipelines, flaring). The rest of chapter 3 is oil and gas
production, and the other chapters are carbon storage, mining and fuel
safety. A rulemaking yields one candidate when proposed and a second when
adopted, each dated by its conference day. The page is short and most runs
are quiet.

Individual rate cases and pipeline permits are dockets of the Hearings
Division, not rulemakings, and never appear on this page.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, get_with_retry, extract_pdf_text,
                  looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_us_common import REGION, us_date  # noqa: F401

INSTITUTION = "Railroad Commission of Texas"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.rrc.texas.gov"
LISTING = f"{BASE}/general-counsel/rules/proposed-rules/"
PREFIX = "gas-us-rrc"

CHAPTERS = {"7": "Gas Services", "8": "Pipeline Safety"}
# Chapter 3 is mostly drilling and production; these are its gas-supply rules.
_CH3_GAS = re.compile(
    r"§+\s*3\.6[56]\b|§+\s*3\.107\b|critical (natural gas|infrastructure|designation)|"
    r"weather (emergency|preparedness)|weatheri[sz]ation|natural gas (pipeline|suppl|stor)|"
    r"gas (pipeline|utilit|storage|gathering)|flar(e|ing)|underground (gas|hydrocarbon) storage",
    re.I)
# "(Contact Name, 512-463-0000)" at the end of the title cell.
_CONTACT = re.compile(r"\s*\([^()]*\d{3}-\d{3}-\d{4}[^()]*\)\s*$")
_STEPS = (("proposal approved at conference", "proposed rule"),
          ("adoption approved at conference", "adopted rule"))


def _entries(soup):
    """(chapter number, {label: <li> of its value}) for every rulemaking listed."""
    for panel in soup.select("div.panel"):
        head = panel.select_one(".panel-title")
        m = re.search(r"Chapter\s+(\d+)", head.get_text(" ", strip=True)) if head else None
        if not m:
            continue
        for ul in panel.select("ul.ProposedSubList"):
            items = ul.find_all("li", recursive=False)
            pairs = {}
            for label, value in zip(items[0::2], items[1::2]):
                pairs[" ".join(label.get_text(" ", strip=True).lower().split())] = value
            yield m.group(1), pairs


def _clean(li) -> str:
    return " ".join(li.get_text(" ", strip=True).split()).lstrip("- –").strip()


def discover(session):
    r = get_with_retry(session, LISTING, timeout=60)
    soup = BeautifulSoup(r.text, "html.parser")
    found: dict[str, Candidate] = {}
    seen = 0
    for chapter, pairs in _entries(soup):
        title_li = pairs.get("rule title & contact person")
        title = _CONTACT.sub("", _clean(title_li)) if title_li else ""
        if len(title) < 6:
            continue                               # an empty chapter
        seen += 1
        if not (chapter in CHAPTERS or (chapter == "3" and _CH3_GAS.search(title))):
            continue
        area = CHAPTERS.get(chapter, "Oil and Gas")
        for label, kind in _STEPS:
            li = next((v for k, v in pairs.items() if k.startswith(label)), None)
            if li is None:
                continue
            day = us_date(_clean(li))
            link = li.find("a", href=re.compile(r"\.pdf(\?|$)", re.I))
            if not day or not link:
                continue
            url = urljoin(BASE, link["href"])
            sid = f"{PREFIX}-{slugify(url.rsplit('/', 1)[-1].rsplit('.', 1)[0], 70)}"
            found.setdefault(sid, Candidate(
                sid, f"RRC {kind}, 16 TAC chapter {chapter} ({area}): {title}"[:300], day, url))
    if not seen:
        raise CollectorError("RRC proposed-rules page listed no rulemaking: layout may have changed")
    if not found:
        raise QuietRun("No gas utility or pipeline rulemaking among the RRC's open proposals",
                       seen=seen)
    return LISTING, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    if not looks_like_pdf(r):
        raise CollectorError(f"RRC rule document is not a PDF: {candidate.url}")
    text = extract_pdf_text(r.content)
    if len(text) < 200:
        raise CollectorError(f"RRC rule PDF carries no text layer: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
