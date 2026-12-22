"""Brugel, gas — Brussels-Capital regulator, the gas counterpart of
sources/brugel.py.

Discovery: the same server-rendered lists sources/brugel.py reads: the
document lists for decisions, opinions (avis) and proposals, and the news and
consultations pages. Each document card carries subject tags;
sources/brugel.py drops the cards tagged gas alone and this adapter keeps
every card tagged gas (or naming gas in its title). That covers Sibelga's
gas distribution tariffs and their methodology, the technical regulation for
the gas distribution network, the gas network development plan, and
Brugel's opinions on draft ordinances for the gas market.

Dropped: cards about customer rights, complaints, compensation and public
service missions (the retail side), the joint statistical report of the
Belgian regulators, and water.

Content: for a document, the summary from the list and the text of the PDF;
for a news item, the article page. French is read.
"""
from __future__ import annotations

import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  html_to_text, extract_pdf_text, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401

INSTITUTION = "Brugel"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://brugel.brussels"
DOCUMENT_LISTS = (f"{BASE}/documents/decisions/rechercher",
                  f"{BASE}/documents/recommendations/rechercher",
                  f"{BASE}/documents/proposals/rechercher")
NEWS_LISTS = (f"{BASE}/actualites", f"{BASE}/actualites/consultations")

_PUBLISHED = re.compile(r"Parution:\s*(\d{2})\.(\d{2})\.(\d{4})")
_DOTTED = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")
_NEWS_ID = re.compile(r"/actualites/(?:consultations/)?[^/]*?-(\d+)$")
_GAS = re.compile(r"\bgaz\b|biométhane", re.I)
_RETAIL_TAGS = {"claims", "compensation", "customer_rights", "water"}
_SKIP = re.compile(r"agrément|organigramme|désignation de membres|^vidéo|conférence|cahiers thématiques|"
                   r"recrutement|rapport commun|missions de service public|statistiques|"
                   r"protection des consommateurs|client[s]? protégé", re.I)

_META: dict[str, str] = {}


def _documents(html: str, dates: list[str] | None = None) -> tuple[int, list[Candidate]]:
    soup = BeautifulSoup(html, "html.parser")
    out, cards = [], 0
    for card in soup.select("div.document"):
        head = card.select_one("a.post-title")
        pdf = card.select_one('a[href*="/publication/document/"]')
        if not head or not pdf:
            continue
        cards += 1
        title = " ".join(head.get_text(" ", strip=True).split())
        flat = " ".join(card.get_text(" ", strip=True).split())
        d = _PUBLISHED.search(flat) or _DOTTED.search(flat)
        if d and dates is not None:
            dates.append(f"{d.group(3)}-{d.group(2)}-{d.group(1)}")
        tags = {c[4:] for c in card.get("class", []) if c.startswith("tag-")}
        if not ("gas" in tags or _GAS.search(title)):
            continue
        if tags & _RETAIL_TAGS or _SKIP.search(title):
            continue
        sid = f"gas-brugel-doc-{slugify(pdf['href'].rsplit('/', 1)[-1].rsplit('.', 1)[0], 70)}"
        desc = card.select_one(".document-description")
        _META[sid] = " ".join(desc.get_text(" ", strip=True).split()) if desc else ""
        out.append(Candidate(sid, title[:300], f"{d.group(3)}-{d.group(2)}-{d.group(1)}" if d else None,
                             urljoin(BASE, pdf["href"])))
    return cards, out


def _news(html: str, dates: list[str] | None = None) -> tuple[int, list[Candidate]]:
    soup = BeautifulSoup(html, "html.parser")
    out, cards = [], 0
    for head in soup.select('a.post-title[href^="/actualites/"]'):
        m = _NEWS_ID.search(head["href"])
        if not m:
            continue
        cards += 1
        title = " ".join(head.get_text(" ", strip=True).split())
        box = head.find_parent(class_="article-details") or head.parent.parent
        d = _DOTTED.search(box.get_text(" ", strip=True)) if box else None
        if d and dates is not None:
            dates.append(f"{d.group(3)}-{d.group(2)}-{d.group(1)}")
        if not title or not _GAS.search(title) or _SKIP.search(title):
            continue
        out.append(Candidate(f"gas-brugel-news-{m.group(1)}", title[:300],
                             f"{d.group(3)}-{d.group(2)}-{d.group(1)}" if d else None,
                             urljoin(BASE, head["href"])))
    return cards, out


def discover(session):
    found: dict[str, Candidate] = {}
    cards_seen = 0
    errors = []
    for parser, urls in ((_documents, DOCUMENT_LISTS), (_news, NEWS_LISTS)):
        for url in urls:
            try:
                cards, items = parser(get_with_retry(session, url, timeout=60).text)
            except CollectorError as exc:
                errors.append(f"{url.rsplit('/', 2)[-2]}: {exc}")
                continue
            cards_seen += cards
            for c in items:
                found.setdefault(c.source_id, c)
    if not cards_seen:
        raise UpstreamUnavailable("Brugel lists yielded no entries. " + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("Brugel lists held no gas item this run", seen=cards_seen)
    return " + ".join(DOCUMENT_LISTS + NEWS_LISTS) + " (gas tag)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    if candidate.source_id.startswith("gas-brugel-doc-"):
        text = extract_pdf_text(r.content).strip()
        summary = _META.get(candidate.source_id) or ""
        text = "\n\n".join(p for p in (candidate.title, summary, text) if p)
    else:
        soup = BeautifulSoup(r.text, "html.parser")
        for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form"]):
            tag.decompose()
        text = f"{candidate.title}\n\n{html_to_text(soup.select_one('main') or soup).strip()}"
    if len(text) < 200:
        raise CollectorError(f"Brugel document yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


def discover_archive(session, start: str, end: str):
    """Backfill: each list pages as <list>/page/N (newest first); a list is
    walked until a page's oldest card is dated before the window."""
    found: dict[str, Candidate] = {}
    for parser, urls in ((_documents, DOCUMENT_LISTS), (_news, NEWS_LISTS)):
        for url in urls:
            for page in range(1, 25):
                try:
                    r = get_with_retry(session, url if page == 1 else f"{url}/page/{page}", timeout=60)
                except CollectorError:
                    if page == 1:
                        raise
                    break
                dates: list[str] = []
                cards, items = parser(r.text, dates)
                for c in items:
                    found.setdefault(c.source_id, c)
                if not cards or not dates or min(dates) < start:
                    break
    return " + ".join(f"{u}/page/N" for u in DOCUMENT_LISTS + NEWS_LISTS) + " (gas tag)", list(found.values())
