"""LBMA — London Bullion Market Association: Good Delivery, responsible
sourcing and market rules for gold and silver.

Discovery: the News and Insights page, lbma.org.uk/articles. The page is
served whole, with every article (title, address, topic badge, date) written
into it as a list the page filters in the browser; that list is read
directly. robots.txt disallows only /cache/.

LBMA sets the rules of the London precious-metals market: the Good Delivery
List (which refiners' bars are accepted, with additions, suspensions and
incident reviews), the Responsible Gold and Silver Guidance, the Global
Precious Metals Code, and its formal responses to regulators' consultations
(the FCA, the PRA, Basel liquidity treatment of gold). The benchmark
administrator's consultations on the LBMA prices are announced here too.

Kept: Good Delivery and responsible-sourcing items, and any title that names
a rule, a consultation or a response to one. Dropped: clearing and vault
data, market reports and forecasts, newsletters, the Alchemist, conferences
and webinars, membership news and litigation updates.
"""
from __future__ import annotations

import html
import re

from core import Candidate, CollectorError, QuietRun, get_with_retry, slugify
from sources.metals_common import REGION  # noqa: F401
from sources.metals_common_eu import page_text

INSTITUTION = "LBMA (London Bullion Market Association)"
DOCUMENT_TYPE = "MARKET_OPERATOR"

LISTING = "https://www.lbma.org.uk/articles"
MAX_ITEMS = 25

_ENTRY = re.compile(
    r"title:\s*'((?:[^'\\]|\\.)*)',\s*slug:\s*'([^']+)',\s*url:\s*'([^']+)'"
    r"(?:(?!title:\s*').)*?badge:\s*'([^']*)'(?:(?!title:\s*').)*?added_on:\s*'(\d{4}-\d{2}-\d{2})",
    re.S)
_RULE_BADGE = re.compile(r"good delivery news|responsible sourcing", re.I)
_RULE = re.compile(
    r"\b(good delivery|gdl|responsible (?:gold|silver|sourcing)|guidance|rules?|rulebook|"
    r"consultations?|call for input|feedback statement|respon(?:se|ds)|precious metals code|"
    r"standards?|specifications?|methodolog\w+|suspended|removed from|added to|incident review|"
    r"complaint|price auctions?|price actions?|regulat\w+|basel|nsfr|hqla|sanctions?|fatf)\b", re.I)
_DROP = re.compile(
    r"clearing data|vault data|market report|newsletter|survey|forecast|webinar|conference|"
    r"forum|register now|registration|session spotlight|alchemist|podcast|annual report|"
    r"sustainability|litigation|service disruption|correcting|misleading|website|"
    r"approved weigher|clearing member|joins? |appoint", re.I)


def _wanted(title: str, badge: str = "") -> bool:
    if _DROP.search(title):
        return False
    return bool(_RULE_BADGE.search(badge) or _RULE.search(title))


def discover(session):
    r = get_with_retry(session, LISTING, timeout=60)
    page = r.content.decode("utf-8", "replace")
    entries = _ENTRY.findall(page)
    if not entries:
        raise CollectorError("LBMA articles page carried no article list: page format changed")
    rows = []
    for title, slug, url, badge, day in entries:
        title = " ".join(html.unescape(title.replace("\\'", "'")).split())
        badge = html.unescape(badge).strip()
        if not title or "/articles/" not in url or not _wanted(title, badge):
            continue
        rows.append((day, Candidate(f"metals-lbma-{slugify(slug)}", title, day, url)))
    if not rows:
        raise QuietRun("No rule item among the LBMA articles", seen=len(entries))
    rows.sort(key=lambda row: row[0], reverse=True)
    found: dict[str, Candidate] = {}
    for _, c in rows:
        found.setdefault(c.source_id, c)
    return LISTING, list(found.values())[:MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    return page_text(session, candidate, selectors=(".article", "main"), minimum=200)
