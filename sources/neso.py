"""NESO (National Energy System Operator, GB).

Discovery: the site RSS firehose (all newly published nodes, with a noise
blocklist) plus the code-modification sitemap (CUSC/Grid Code/STC changes,
newest by lastmod). Documents are PDFs at /document/{id}/download; code-mod
pages are server-rendered HTML.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, get_with_retry, extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS

INSTITUTION = "NESO"
DOCUMENT_TYPE = "TSO"

BASE = "https://www.neso.energy"
CODEMOD_SITEMAP = f"{BASE}/code-modification/sitemap.xml"
MAX_CODEMODS = 25
SM_NS = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}

NOISE = re.compile(
    r"\b(foi|freedom of information|daily|weekly|carbon intensity|outturn|"
    r"demand forecast|wind forecast|transparency data|gas quality)\b|"
    # Sitemap documents carry their file names: daily operations reports,
    # agendas and monthly statistics are routine.
    r"gbesodailyreport|\bagenda\b|monthly electricity report|monthly balancing costs|"
    r"\bmbss\b|\bpa report\b", re.I)


def _source_id(url: str) -> str:
    path = urlparse(url).path.strip("/")
    m = re.search(r"/document/(\d+)/", url)
    if m:
        return f"neso-document-{m.group(1)}"
    return f"neso-{slugify(path.split('/')[-1])}"


def _iso(raw: str) -> str | None:
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date().isoformat()
    except (ValueError, AttributeError):
        return None


# /rss.xml has redirected to the home page since December 2026 (found in the
# backfill audit), so the firehose it carried is read from the site's
# sitemaps instead: news articles, press releases and documents. A sitemap
# entry carries only an address and a last-modified date; a document's title
# is its file name, read from a HEAD request.
SITEMAPS = {"article": f"{BASE}/article/sitemap.xml", "press": f"{BASE}/press-release/sitemap.xml"}
DOC_SITEMAP = f"{BASE}/document/sitemap.xml"
LIVE_PAGES, LIVE_DOCS = 10, 30
_DOC_SKIP_EXT = (".xlsx", ".xls", ".csv", ".zip", ".json", ".xml")


def _sitemap_entries(session, url):
    r = get_with_retry(session, url, timeout=60)
    root = ET.fromstring(r.content)
    out = []
    for url_el in root.findall(".//sm:url", SM_NS):
        loc = (url_el.findtext("sm:loc", default="", namespaces=SM_NS) or "").strip()
        lastmod = _iso(url_el.findtext("sm:lastmod", default="", namespaces=SM_NS) or "")
        if loc:
            out.append((lastmod or "0000-00-00", loc))
    subs = [(x.findtext("sm:loc", default="", namespaces=SM_NS) or "").strip()
            for x in root.findall(".//sm:sitemap", SM_NS)]
    return out, [u for u in subs if u]


def _doc_title(session, url) -> str | None:
    """File name of a /document/{id}/download, or None for data files."""
    try:
        r = session.head(url, allow_redirects=True, timeout=30)
    except Exception:
        return None
    m = re.search(r'filename="?([^";]+)"?', r.headers.get("content-disposition") or "")
    if not m or m.group(1).lower().endswith(_DOC_SKIP_EXT):
        return None
    return " ".join(m.group(1).rsplit(".", 1)[0].replace("_", " ").replace("-", " ").split())


def _pages(session, start=None, end=None, newest=None):
    """Articles and press releases, in a date window or the newest few."""
    found = []
    for kind, url in SITEMAPS.items():
        try:
            entries, _ = _sitemap_entries(session, url)
        except (CollectorError, ET.ParseError):
            continue
        entries.sort(reverse=True)
        if newest:
            entries = entries[:newest]
        for lastmod, loc in entries:
            if start and not (start <= lastmod <= end):
                continue
            found.append(Candidate(_source_id(loc), "", None if lastmod == "0000-00-00" else lastmod, loc))
    return found


def _documents(session, start=None, end=None, newest=None):
    """Documents from the paged document sitemap, titled by file name."""
    try:
        _, pages = _sitemap_entries(session, DOC_SITEMAP)
    except (CollectorError, ET.ParseError):
        return []
    entries = []
    # Pages run oldest to newest; the live run needs only the last two.
    for page in (pages[-2:] if newest else pages):
        try:
            got, _ = _sitemap_entries(session, page)
        except (CollectorError, ET.ParseError):
            continue
        entries += got
    entries.sort(reverse=True)
    if start:
        entries = [e for e in entries if start <= e[0] <= end]
    if newest:
        entries = entries[:newest]
    found = []
    for lastmod, loc in entries:
        title = _doc_title(session, loc)
        if not title or NOISE.search(title):
            continue
        found.append(Candidate(_source_id(loc), title, lastmod, loc))
    return found


def _codemods(session, start=None, end=None, newest=None):
    try:
        entries, _ = _sitemap_entries(session, CODEMOD_SITEMAP)
    except (CollectorError, ET.ParseError):
        return []
    entries.sort(reverse=True)
    if start:
        entries = [e for e in entries if start <= e[0] <= end]
    if newest:
        entries = entries[:newest]
    return [Candidate(_source_id(loc), "", None if lastmod == "0000-00-00" else lastmod, loc)
            for lastmod, loc in entries]


def discover(session):
    found: dict[str, Candidate] = {}
    for c in (_pages(session, newest=LIVE_PAGES) + _documents(session, newest=LIVE_DOCS)
              + _codemods(session, newest=MAX_CODEMODS)):
        found.setdefault(c.source_id, c)
    if not found:
        raise CollectorError("NESO discovery returned no candidates")
    return f"{BASE} sitemaps (articles, press releases, documents, code modifications)", list(found.values())


def discover_archive(session, start: str, end: str):
    """Backfill: the same sitemaps filtered by last-modified date. A page or
    document edited after the window falls outside it."""
    found: dict[str, Candidate] = {}
    for c in (_pages(session, start, end) + _documents(session, start, end) + _codemods(session, start, end)):
        found.setdefault(c.source_id, c)
    return f"{BASE} sitemaps, {start}..{end}", list(found.values())


MIN_PDF_TEXT = 200

# fetch_content may move a candidate's date (see _refine_date), so the
# backfill and the live run re-check the window after fetching.
DATE_REFINED_ON_FETCH = True

# The sitemap's last-modified date says when NESO last touched a page on its
# website, not when the document was published. A site reorganisation re-stamps
# years of old documents, and the 2026 backfill took them in as 2026
# developments: 27 entries rested on PDFs created in 2023-2025 (median gap
# about 600 days; audit of 24 Dec 2026). The PDF's own creation date is the
# better witness. It is used only when it is clearly older than the sitemap
# date: a document is routinely finished some days or weeks before it is
# published, and that small gap must not push a fresh document out of the
# live window.
STALE_PDF_DAYS = 45


def _pdf_created(pdf_bytes: bytes) -> str | None:
    try:
        from pypdf import PdfReader
        import io
        meta = PdfReader(io.BytesIO(pdf_bytes)).metadata or {}
        m = re.search(r"(20\d\d)(\d\d)(\d\d)", str(meta.get("/CreationDate") or ""))
        if not m:
            return None
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date().isoformat()
    except Exception:
        return None


def _refine_date(candidate: Candidate, pdf_bytes: bytes) -> None:
    """Replace a sitemap date with the PDF's creation date when the PDF is
    more than STALE_PDF_DAYS older. A PDF with no creation date keeps the
    sitemap date."""
    created = _pdf_created(pdf_bytes)
    if not created:
        return
    if not candidate.publication_date:
        candidate.publication_date = created
        return
    try:
        gap = (datetime.fromisoformat(candidate.publication_date) - datetime.fromisoformat(created)).days
    except ValueError:
        return
    if gap > STALE_PDF_DAYS:
        candidate.publication_date = created


def _pdf_text_or_refuse(session, url: str, response) -> str:
    """Extract a PDF's text, re-downloading once before giving up.

    A PDF that yields no text is either a truncated or corrupt download, which a
    second request usually fixes, or a scanned image, which nothing here can fix.
    Returning the raw stream instead is the expensive failure: on 4 Sept 2026 a
    NESO PDF whose extraction failed was stored as 86KB of object streams,
    reached the analysis models, tokenised to 174k input tokens and cost $0.67
    to produce an event that said the content was unreadable. One extra request
    is far cheaper than that, so retry, then refuse.

    Refusing raises, which core.py records as a skip. That loses the document —
    but a document TRACK cannot read is not a document it can report on.
    """
    try:
        text = extract_pdf_text(response.content)
    except CollectorError:
        text = ""
    if len(text.strip()) >= MIN_PDF_TEXT:
        return text

    retry = get_with_retry(session, url, timeout=120)
    try:
        text = extract_pdf_text(retry.content)
    except CollectorError as exc:
        raise CollectorError(f"PDF text extraction failed twice for {url}: {exc}")
    if len(text.strip()) >= MIN_PDF_TEXT:
        return text

    raise CollectorError(
        f"PDF at {url} yielded no extractable text after a retry "
        f"({len(response.content)} bytes downloaded); refusing to submit the raw stream"
    )


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)

    # NESO serves PDFs both from /document/{id}/download and straight from
    # plain content paths (e.g. /gc0186-workgroup-consultation), so trust the
    # response rather than the URL shape.
    if looks_like_pdf(r):
        if not candidate.title:
            cd = r.headers.get("content-disposition") or ""
            m = re.search(r'filename="([^"]+)"', cd)
            if m:
                candidate.title = m.group(1).rsplit(".", 1)[0]
        _refine_date(candidate, r.content)
        return _pdf_text_or_refuse(session, candidate.url, r)

    soup = BeautifulSoup(r.text, "html.parser")
    h1 = soup.find("h1")
    if h1:
        title = " ".join(h1.get_text(" ", strip=True).split())
        if len(title) > 8:
            candidate.title = title
    if not candidate.title:
        candidate.title = candidate.source_id

    main = soup.find("article") or soup.find("main") or soup
    text = html_to_text(main)

    # NESO pages inline ~1.2MB of assets and nav; the attached PDF is the
    # authoritative content whenever one exists.
    doc_link = main.select_one('a[href*="/document/"][href$="/download"]')
    if doc_link:
        try:
            pr = get_with_retry(session, urljoin(BASE, doc_link["href"]), timeout=90)
            pdf_text = extract_pdf_text(pr.content)
            if pdf_text:
                _refine_date(candidate, pr.content)
                return (f"{candidate.title}\n\n" + pdf_text)[:MAX_CONTENT_CHARS]
        except CollectorError:
            pass
    return text


# Grid Code (GC0186) and CUSC (CMP479) modification proposals. Discovery pulls
# the code-modification sitemap wholesale, so these arrive on every run; they are
# connection standards and use-of-system charging, which TRACK does not cover.
# Deliberately narrow: BSC modifications (P462, P521 — via elexon.py) and
# Capacity Market items are market design and must keep passing. Requiring
# digits stops the prefixes matching ordinary words.
CODE_MOD_OUT_OF_SCOPE = re.compile(r"\b(?:gc|cmp)\d{3,4}\b")


def is_out_of_scope(candidate: Candidate) -> bool:
    t = candidate.title.lower()
    if any(x in t for x in ("gas ", "hydrogen", "vacanc", "careers", "annual report and accounts")):
        return True
    return bool(CODE_MOD_OUT_OF_SCOPE.search(t))
