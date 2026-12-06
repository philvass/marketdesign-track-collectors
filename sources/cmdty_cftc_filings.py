"""CFTC industry filings — rule and product submissions of the US commodity
exchanges (CBOT, NYMEX, COMEX, CME, ICE Futures U.S.).

A US exchange cannot change a rule or list a contract without filing it with
the CFTC, which publishes every submission. That makes the CFTC's tables the
one official, openly readable record of what CME Group and ICE Futures U.S.
change: amendments to position limits and accountability levels, delivery and
warehousing rules, settlement procedures, price-limit tables, block
thresholds, and each new or amended contract. (CME Group's own notices are
behind a bot wall and are not read.)

Discovery: the two public tables under
cftc.gov/IndustryOversight/IndustryFilings, "Designated Contract Market
Rules" and "... Products", each asked for one exchange at a time with the
table's own Organization filter (newest fifty filings each). cftc.gov's
robots.txt allows this to a general client.

The rule table is dominated by fee and incentive programmes, and by equity,
rates, FX, crypto and event-contract filings; the shared exchange filter and
a local "program" rule drop those. Product filings carry the CFTC's own
category, so they are kept on that: agriculture, metals, petroleum.

Content: the filing record and the text of the exchange's submission PDF.
"""
from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, extract_pdf_text,
                  get_with_retry, html_to_text, looks_like_pdf, MAX_CONTENT_CHARS)
from sources.commodities_common import (REGION, names_product, not_ours,  # noqa: F401
                                        notice_in_scope)

INSTITUTION = "CFTC industry filings (CME Group, ICE Futures U.S.)"
DOCUMENT_TYPE = "REGULATOR"

BASE = "https://www.cftc.gov"
RULES = f"{BASE}/IndustryOversight/IndustryFilings/TradingOrganizationRules"
PRODUCTS = f"{BASE}/IndustryOversight/IndustryFilings/TradingOrganizationProducts"
# Exchanges that list oil, metal or agricultural contracts. Nodal (power) and
# the event-contract and crypto venues are left out.
ORGANIZATIONS = ("CBOT", "NYMEX", "COMEX", "CME", "ICE US")

# Every "... Program" filing is a fee, rebate or market-maker scheme.
_PROGRAM = re.compile(r"\bprograms?\b|see filing", re.I)
_OUR_CATEGORY = re.compile(r"agricultur|metal|natural resource|petroleum|energy|commodit", re.I)
_NOT_OUR_SUBCATEGORY = re.compile(r"natural gas|electric|power|emission|carbon|weather", re.I)

_GROUP_PAGES: dict[str, list[str]] = {}


def _day(raw: str) -> str | None:
    try:
        return datetime.strptime(raw.strip(), "%m/%d/%Y").date().isoformat()
    except ValueError:
        return None


def _rows(session, listing: str, org: str):
    r = get_with_retry(session, listing, timeout=45, params={"Organization": org})
    soup = BeautifulSoup(r.text, "html.parser")
    for tr in soup.select("table tr"):
        cells = [" ".join(td.get_text(" ", strip=True).split()) for td in tr.find_all("td")]
        a = tr.find("a", href=re.compile(r"/TradingOrganization(?:Rules|Products)/\d+"))
        if a and len(cells) >= 6:
            yield cells, urljoin(BASE, a["href"])


def _same_filing(description: str) -> str:
    """CME Group files one amendment once per exchange; fold the copies."""
    text = re.sub(r"\b(?:CME|CBOT|NYMEX|COMEX) Submission No\..*$", "", description, flags=re.I)
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()[:160]


def discover(session):
    seen = 0
    errors: list[str] = []
    rules: dict[tuple, dict] = {}
    products: dict[tuple, dict] = {}
    for org in ORGANIZATIONS:
        try:
            for cells, url in _rows(session, RULES, org):
                seen += 1
                description = cells[1]
                if _PROGRAM.search(description) or not notice_in_scope(description):
                    continue
                g = rules.setdefault((_day(cells[2]), _same_filing(description)),
                                     {"orgs": [], "ids": {}, "description": description})
                g["orgs"].append(cells[0])
                g["ids"][int(url.rsplit("/", 1)[-1])] = url
            for cells, url in _rows(session, PRODUCTS, org):
                seen += 1
                if len(cells) < 7:
                    continue
                name, category, sub = cells[1], cells[5], cells[6]
                ours = (_OUR_CATEGORY.search(category) and not _NOT_OUR_SUBCATEGORY.search(sub)
                        ) or names_product(name)
                if not ours or not_ours(name) or not _day(cells[4]):
                    continue
                # An exchange lists a family of contracts in one submission, a
                # row per contract: one candidate per exchange and day.
                g = products.setdefault((cells[0], _day(cells[4])), {"names": [], "ids": {}})
                g["names"].append(name)
                g["ids"][int(url.rsplit("/", 1)[-1])] = url
        except CollectorError as exc:
            errors.append(f"{org}: {exc}")
    if not seen:
        raise UpstreamUnavailable(
            f"CFTC industry filings tables unreadable ({'; '.join(errors)[:300] or 'no rows'})")

    found: dict[str, Candidate] = {}
    for (day, _), g in rules.items():
        first = min(g["ids"])
        sid = f"cmdty-cftc-filing-rule-{first}"
        orgs = "/".join(dict.fromkeys(g["orgs"]))
        found[sid] = Candidate(sid, f"{orgs}: {g['description']}"[:300], day, g["ids"][first])
    for (org, day), g in products.items():
        sid = f"cmdty-cftc-filing-products-{org.lower().replace(' ', '')}-{day}"
        names = list(dict.fromkeys(g["names"]))
        more = f" and {len(names) - 4} more" if len(names) > 4 else ""
        title = f"{org} product filing, {len(names)} contract(s): {'; '.join(names[:4])}{more}"
        found[sid] = Candidate(sid, title[:300], day, g["ids"][min(g["ids"])])
        _GROUP_PAGES[sid] = [g["ids"][i] for i in sorted(g["ids"])]
    if not found:
        raise QuietRun(f"no commodity rule or product filing among {seen} CFTC filings", seen=seen)
    return f"{RULES} + {PRODUCTS} (by organization)", list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    parts = [candidate.title]
    links: list[str] = []
    # A product group has a record page per contract; the first few name the
    # submission documents, which the contracts of one filing share.
    for page in (_GROUP_PAGES.get(candidate.source_id) or [candidate.url])[:4]:
        r = get_with_retry(session, page, timeout=45)
        soup = BeautifulSoup(r.text, "html.parser")
        links += [urljoin(BASE, a["href"]) for a in soup.find_all("a", href=True)
                  if "/filings/" in a["href"]]
        record = soup.select_one(".region-content") or soup.find("main") or soup
        parts.append(html_to_text(record))
    budget = MAX_CONTENT_CHARS - sum(len(p) for p in parts)
    for link in list(dict.fromkeys(links))[:3]:
        if budget < 2000:
            break
        try:
            d = get_with_retry(session, link, timeout=90)
        except CollectorError:
            continue
        if not looks_like_pdf(d):
            continue
        try:
            text = extract_pdf_text(d.content, max_chars=budget)
        except CollectorError:
            continue
        if text:
            parts.append(text)
            budget -= len(text)
    return "\n\n".join(p for p in parts if p)[:MAX_CONTENT_CHARS]
