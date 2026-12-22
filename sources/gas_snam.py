"""Snam — the Italian gas transmission operator (Snam Rete Gas), with its
storage (Stogit) and regasification businesses.

Discovery: the commercial news list (snam.it/it/i-nostri-business/news.html,
"News commerciale"), read through a rendered fetch. The site is a React
application over Adobe Experience Manager: a plain request returns an empty
shell, and the list is filled by the page's script, so NEEDS_BROWSER is set.
The rendered page carries the ten newest items with date and title, newest
first. This is where Snam tells shippers about network-code updates and
their consultations, new and changed services (capacity, storage,
counter-flow, default and liquidity services under a decree or an ARERA
resolution), tariffs and charges. Webinars, thematic round tables, their
slides, session timetables and system go-lives are dropped by the operator
filter (gas_common_tso.is_tso_rule). The Italian edition is read: it is the
complete one.

Articles do not need the browser: every page has a JSON twin
(<page>.model.json) holding the publication date, the body and the attached
documents, read with a plain request.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, looks_like_pdf, render_html, slugify, MAX_CONTENT_CHARS)
from sources.gas_common import REGION  # noqa: F401
from sources.gas_common_tso import is_tso_rule, parse_date

INSTITUTION = "Snam"
DOCUMENT_TYPE = "TSO"
NEEDS_BROWSER = True

BASE = "https://www.snam.it"
LISTING = f"{BASE}/it/i-nostri-business/news.html"
_NEWS_PATH = "/it/i-nostri-business/news/"


def discover(session):
    soup = BeautifulSoup(render_html(LISTING, timeout=90, virtual_time_ms=15000), "html.parser")
    found: dict[str, Candidate] = {}
    seen = 0
    for a in soup.select(f'a[href*="{_NEWS_PATH}"]'):
        title_el = a.select_one(".title-card") or a.find(["h2", "h3"])
        if not title_el:
            continue
        title = " ".join(title_el.get_text(" ", strip=True).split())
        url = urljoin(BASE, a["href"])
        slug = urlparse(url).path.rstrip("/").split("/")[-1].removesuffix(".html")
        if len(title) < 10 or not slug:
            continue
        seen += 1
        if not is_tso_rule(title):
            continue
        date_el = a.select_one(".date")
        sid = f"gas-snam-{slugify(slug, 70)}"
        found.setdefault(sid, Candidate(
            sid, title, parse_date(date_el.get_text() if date_el else ""), url))
    if not seen:
        raise UpstreamUnavailable("Snam commercial news rendered without items (the list did not load)")
    if not found:
        raise QuietRun(f"no rule-related item among the {seen} newest Snam commercial news", seen=seen)
    return LISTING, list(found.values())


def is_out_of_scope(candidate: Candidate) -> bool:
    return not is_tso_rule(candidate.title)


def _fragment(node):
    """The news content fragment inside a page model."""
    if isinstance(node, dict):
        if str(node.get(":type", "")).endswith("content-fragment-news-press-releases"):
            return node
        for value in node.values():
            hit = _fragment(value)
            if hit:
                return hit
    elif isinstance(node, list):
        for value in node:
            hit = _fragment(value)
            if hit:
                return hit
    return None


def fetch_content(session, candidate: Candidate) -> str:
    model_url = candidate.url.removesuffix(".html") + ".model.json"
    r = get_with_retry(session, model_url, timeout=45, headers={"Accept": "application/json"})
    try:
        fragment = _fragment(r.json())
    except ValueError:
        fragment = None
    if not fragment:
        raise CollectorError(f"Snam article model carried no news fragment: {model_url}")
    elements = fragment.get("elements") or {}

    def value(key):
        return (elements.get(key) or {}).get("value")

    body = BeautifulSoup(str(value("description") or ""), "html.parser").get_text("\n", strip=True)
    parts = [str(fragment.get("pageTitle") or candidate.title), body]

    published = value("datePublication")
    if not candidate.publication_date and isinstance(published, (int, float)):
        candidate.publication_date = datetime.fromtimestamp(
            published / 1000, tz=timezone.utc).date().isoformat()

    documents = value("document") or []
    if isinstance(documents, str):
        documents = [documents]
    documents = list(documents) + [d.get("path") or d.get("url") or "" for d in
                                   (fragment.get("docsElement") or []) if isinstance(d, dict)]
    for doc in [d for d in documents if d][:3]:
        if sum(len(p) for p in parts) > MAX_CONTENT_CHARS - 2000:
            break
        try:
            pr = get_with_retry(session, urljoin(BASE, doc), timeout=90)
            if looks_like_pdf(pr):
                text = extract_pdf_text(pr.content)
                if text:
                    parts.append(f"--- Attached document ---\n{text}")
        except CollectorError:
            continue
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"Snam article yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


SITEMAP = f"{BASE}/sitemap.xml"


def discover_archive(session, start: str, end: str):
    """Backfill: the rendered list holds only the ten newest items, so the
    articles are found in the site's sitemap (/it/i-nostri-business/news/<year>/),
    and each article's JSON twin gives its title and publication date. The
    sitemap is not in robots.txt but is not disallowed; the models are read
    with a pause between them."""
    r = get_with_retry(session, SITEMAP, timeout=90)
    years = "|".join(str(y) for y in range(int(start[:4]), int(end[:4]) + 1))
    urls = sorted(set(re.findall(
        rf"<loc>({re.escape(BASE + _NEWS_PATH)}(?:{years})/[^<]+\.html)</loc>", r.text)))
    if not urls:
        raise UpstreamUnavailable("Snam sitemap listed no commercial news for the window")
    found: dict[str, Candidate] = {}
    for i, url in enumerate(urls):
        if i:
            time.sleep(1.5)
        try:
            fragment = _fragment(get_with_retry(session, url.removesuffix(".html") + ".model.json",
                                                timeout=45, headers={"Accept": "application/json"}).json())
        except (CollectorError, ValueError):
            continue
        if not fragment:
            continue
        published = ((fragment.get("elements") or {}).get("datePublication") or {}).get("value")
        title = " ".join(str(fragment.get("pageTitle") or "").split())
        if not isinstance(published, (int, float)) or len(title) < 10 or not is_tso_rule(title):
            continue
        day = datetime.fromtimestamp(published / 1000, tz=timezone.utc).date().isoformat()
        if not (start <= day <= end):
            continue
        slug = urlparse(url).path.rstrip("/").split("/")[-1].removesuffix(".html")
        sid = f"gas-snam-{slugify(slug, 70)}"
        found.setdefault(sid, Candidate(sid, title, day, url))
    return f"{SITEMAP} ({_NEWS_PATH}<year>/) + article models", list(found.values())
