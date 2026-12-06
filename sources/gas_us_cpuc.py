"""California PUC — statewide gas rulemakings.

California is the second-largest gas market in the US and the one furthest
into planning the decline of its gas system. The California Public Utilities
Commission decides that in rulemakings, not rate cases: the Long-Term Gas
Planning Rulemaking (R.24-09-012) covers gas-system decarbonisation, the
decommissioning of distribution lines under SB 1221, long-term planning and
the rate-making that follows from it.

Two listings on cpuc.ca.gov, both server-rendered (the site publishes no
robots.txt and answers a plain client):

1. The rulemaking's own page, where staff post the "Selected Proceeding
   Documents": each decision, scoping memo and ruling with its date and a
   link to the document on docs.cpuc.ca.gov. This is the clean rule-level
   list; the full docket card lives in an Oracle APEX application that is
   session-driven and is not read (see the README on CPUC decisions).
2. The news listing, first two pages, for releases that name gas and are
   not one utility's rate case, a safety citation or consumer advice.

Electricity proceedings of the same commission are not collected by any
adapter yet; California's wholesale power design is covered through `caiso`.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  extract_pdf_text, html_to_text, looks_like_pdf, slugify, MAX_CONTENT_CHARS)
from sources.gas_us_common import REGION, LONG_DATE, is_us_noise, long_date, names_gas  # noqa: F401

INSTITUTION = "California Public Utilities Commission (CPUC)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.cpuc.ca.gov"
# (proceeding number, its page). Add a gas rulemaking here when one opens.
PROCEEDINGS = (
    ("R.24-09-012", f"{BASE}/industries-and-topics/natural-gas/long-term-gas-planning-rulemaking"),
)
NEWS = f"{BASE}/news-and-updates/all-news"
NEWS_PAGES = 2
DOC_PREFIX = "gas-us-cpuc-doc"
NEWS_PREFIX = "gas-us-cpuc-news"

_DATED_ITEM = re.compile(rf"^\s*{LONG_DATE.pattern}\s*:\s*(.+)$", re.I | re.S)
_NEWS_DATE = re.compile(r"([A-Z][a-z]+ \d{1,2}, 20\d{2})")
# Consumer advice, safety enforcement and electricity items that mention gas.
_NOT_RULE = re.compile(r"\btips?\b|scam|bill (credit|relief|assistance)|citation|"
                       r"greenhouse|wildfire|electric (rates?|grid)|aliso canyon leak|"
                       r"new filings|get to know|meet ", re.I)


def _proceeding_docs(session, number: str, page: str) -> tuple[list[Candidate], int]:
    soup = BeautifulSoup(get_with_retry(session, page, timeout=60).text, "html.parser")
    found: dict[str, Candidate] = {}
    seen = 0
    for li in (soup.find("main") or soup).find_all("li"):
        own = BeautifulSoup(str(li), "html.parser").find("li")
        for nested in own.find_all(["ul", "ol"]):
            nested.decompose()                     # sub-items are dated entries of their own
        text = " ".join(own.get_text(" ", strip=True).split())
        m = _DATED_ITEM.match(text)
        link = own.find("a", href=re.compile(r"docs\.cpuc\.ca\.gov/.+\.pdf$", re.I))
        if not m or not link:
            continue
        seen += 1
        day = long_date(text)
        title = re.sub(r"\s+([,.)])", r"\1", re.sub(r"\(\s+", "(", m.group(4))).strip(" .")
        url = link["href"]
        sid = f"{DOC_PREFIX}-{slugify(url.rsplit('/', 1)[-1].rsplit('.', 1)[0], 40)}"
        found.setdefault(sid, Candidate(sid, f"CPUC {number}: {title}"[:300], day, url))
    return list(found.values()), seen


def _news(session) -> tuple[list[Candidate], int]:
    found: dict[str, Candidate] = {}
    seen = 0
    for page in range(NEWS_PAGES):
        r = get_with_retry(session, NEWS, timeout=60, params={"page": str(page)} if page else None)
        soup = BeautifulSoup(r.text, "html.parser")
        for item in soup.select("article.news"):
            a = item.select_one(".news__title a[href]")
            if not a:
                continue
            seen += 1
            title = " ".join(a.get_text(" ", strip=True).split())
            if not names_gas(title) or is_us_noise(title) or _NOT_RULE.search(title):
                continue
            day = None
            date_el = item.select_one(".news__date")
            m = _NEWS_DATE.search(date_el.get_text(" ", strip=True)) if date_el else None
            if m:
                try:
                    day = datetime.strptime(m.group(1), "%B %d, %Y").date().isoformat()
                except ValueError:
                    day = None
            url = urljoin(BASE, a["href"])
            sid = f"{NEWS_PREFIX}-{slugify(url.rstrip('/').rsplit('/', 1)[-1], 70)}"
            found.setdefault(sid, Candidate(sid, title, day, url))
    return list(found.values()), seen


def discover(session):
    found: list[Candidate] = []
    seen = 0
    errors: list[str] = []
    for number, page in PROCEEDINGS:
        try:
            docs, n = _proceeding_docs(session, number, page)
            found += docs
            seen += n
        except CollectorError as exc:
            errors.append(f"{number}: {exc}")
    try:
        news, n = _news(session)
        found += news
        seen += n
    except CollectorError as exc:
        errors.append(f"news: {exc}")
    if not seen:
        raise UpstreamUnavailable("CPUC listings unreadable: " + ("; ".join(errors)[:300] or "no rows"))
    if not found:
        raise QuietRun("No gas rulemaking document or release on the CPUC pages read", seen=seen)
    return " + ".join([p for _, p in PROCEEDINGS] + [NEWS]), found


def fetch_content(session, candidate: Candidate) -> str:
    r = get_with_retry(session, candidate.url, timeout=90)
    if looks_like_pdf(r):
        text = extract_pdf_text(r.content)
        if len(text) < 200:
            raise CollectorError(f"CPUC document carries no text layer: {candidate.url}")
        return f"{candidate.title}\n\n{text}"[:MAX_CONTENT_CHARS]
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup.find("article") or soup
    return html_to_text(main)[:MAX_CONTENT_CHARS]
