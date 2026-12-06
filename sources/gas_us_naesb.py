"""NAESB — the North American Energy Standards Board, Wholesale Gas Quadrant.

NAESB writes the business-practice standards of the interstate gas pipelines:
nomination and scheduling timelines, capacity release, flowing gas, invoicing,
the electronic delivery mechanism, and the gas-electric coordination
standards. FERC makes them binding by incorporating each version into its
regulations (the Order No. 587 series, docket RM96-1, which
sources/gas_fedreg.py reads). What NAESB publishes itself is the step before
that: the requests for formal comments on a recommended standard, member
ratification ballots, the adoption of a version, and its reports to FERC.

Discovery: two public pages on naesb.org, plain HTML tables with a date and
a linked document in each row, no login:

  hot.asp    "What's Hot": requests for comments, ratifications, reports
  news.asp   press releases

naesb.org publishes no robots.txt and its terms of use do not restrict
automated reading. The site covers four quadrants; a row is kept when it
names the Wholesale Gas Quadrant (WGQ), gas, pipelines or gas-electric
coordination. Wholesale electric (WEQ) and retail (RMQ) items are dropped.

Content: the linked document, which is a PDF or a Word file. The standards
themselves and the recommendations under comment are copyrighted and sit
behind the member login; they are not requested. The public cover notice
says what is being changed and until when comments run, which is what the
monitor needs.
"""
from __future__ import annotations

import io
import re
import zipfile
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_us_common import REGION, LONG_DATE, is_us_noise, long_date  # noqa: F401

INSTITUTION = "NAESB (North American Energy Standards Board), Wholesale Gas Quadrant"
DOCUMENT_TYPE = "MARKET_OPERATOR"

BASE = "https://www.naesb.org/"
PAGES = (("hot", f"{BASE}hot.asp"), ("press", f"{BASE}news.asp"))
PREFIX = "gas-us-naesb"

_GAS = re.compile(r"\bWGQ\b|wholesale gas|natural gas|\bgas\b|pipelines?\b|"
                  r"gas-electric|RM96-1|order (no\. )?587", re.I)
_NOT_GAS = re.compile(r"greenhouse gas", re.I)
# Informal subcommittee rounds and housekeeping; the formal steps are kept.
_MINOR = re.compile(r"informal comment|minor corrections?|survey|training|"
                    r"advisory council|chair of|meeting announcement|"
                    r"\bretail\b|\bRMQ\b|\bRGQ\b", re.I)


def _in_scope(title: str) -> bool:
    cleaned = _NOT_GAS.sub(" ", title)
    return bool(_GAS.search(cleaned)) and not _MINOR.search(title) and not is_us_noise(title)


def discover(session):
    found: dict[str, Candidate] = {}
    seen = 0
    errors: list[str] = []
    for stream, url in PAGES:
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError as exc:
            errors.append(str(exc))
            continue
        # The rows of hot.asp are never closed, so a parser nests each inside
        # the one before it. The page is cut at every <tr and each piece is
        # parsed on its own.
        for chunk in re.split(r"(?i)<tr\b", r.text)[1:]:
            tr = BeautifulSoup("<table><tr" + chunk, "html.parser")
            cells = tr.find_all("td")
            link = tr.find("a", href=True)
            if len(cells) != 2 or not link:
                continue
            row = " ".join(tr.get_text(" ", strip=True).split())
            day = long_date(cells[0].get_text(" ", strip=True))
            href = link["href"]
            if not day or href.lower().endswith(".asp") or "member_login" in href:
                continue
            seen += 1
            # The date is the first cell; the title is whatever else the row says.
            title = LONG_DATE.sub("", row, count=1).strip(" -–.")
            title = re.sub(r"\s+-\s+", " - ", LONG_DATE.sub("", title, count=1)
                           if LONG_DATE.match(title) else title).strip(" -\u2013.")
            # NAESB also posts FERC's own rules; gas_fedreg reads those at source.
            if len(title) < 12 or title.startswith("FERC ") or not _in_scope(title):
                continue
            doc = urljoin(url, href).replace("http://", "https://")
            sid = f"{PREFIX}-{slugify(doc.rsplit('/', 1)[-1].rsplit('.', 1)[0], 70)}"
            label = "NAESB press release: " if stream == "press" else ""
            found.setdefault(sid, Candidate(sid, (label + title)[:300], day, doc))
    if not seen:
        raise UpstreamUnavailable("NAESB listings unreadable: " + ("; ".join(errors) or "no rows"))
    if not found:
        raise QuietRun("No wholesale gas item among NAESB's current notices", seen=seen)
    return " + ".join(u for _, u in PAGES), list(found.values())


def _docx_text(data: bytes) -> str:
    try:
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise CollectorError(f"Word document could not be opened: {exc}")
    text = re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", xml))
    return "\n".join(line.strip() for line in text.splitlines() if line.strip())


def _doc_text(data: bytes) -> str:
    """Prose from a legacy .doc without a Word parser.

    These notices are one-page letters whose text is stored as plain 8-bit
    runs inside the file. Runs that read as sentences are kept; padding,
    field codes and embedded XML are not.
    """
    parts = []
    for raw in re.findall(rb"[\x20-\x7e\r\n\t\x85\x91-\x97\xa0-\xfe]{40,}", data):
        run = raw.decode("cp1252", "replace").replace("\r", "\n").strip()
        if run.startswith("<?xml") or "HYPERLINK" in run or "PK" in run[:60] and "xml" in run:
            continue
        words = re.findall(r"[A-Za-z]{2,}", run)
        if len(words) < 6 or run.count(" ") < 5 or re.match(r"https?://\S+$", run):
            continue
        parts.append(run)
    return "\n".join(parts)


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    data = r.content
    if looks_like_pdf(r):
        text = extract_pdf_text(data)
    elif data[:4] == b"PK\x03\x04":
        text = _docx_text(data)
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        text = _doc_text(data)
    else:
        raise CollectorError(f"NAESB document is neither PDF nor Word: {candidate.url}")
    if len(text) < 200:
        raise CollectorError(f"NAESB document yielded too little text: {candidate.url}")
    return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
