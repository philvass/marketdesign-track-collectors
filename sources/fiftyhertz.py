"""50Hertz (German TSO, east and Hamburg) — news of 50hertz.com.

The monitor reads the four German TSOs' joint platforms (netztransparenz.de
and regelleistung.net, adapter `german_tsos`) but not their own sites. This
adapter reads 50Hertz's own news: its editions of the joint releases on the
grid-connection procedure (Reifegradverfahren) and on network charges, and
its own announcements on system services, reserves, storage and the market.

Route. https://www.50hertz.com/de/Medien/ is an empty page filled by script
from the DNN "LotesNewsXSP" news module, the same module `german_tsos` reads
on netztransparenz.de. The page prints a `moduleContext` object naming two
addresses: `apiUrl` under /DesktopModules/, which robots.txt forbids and
which is NOT used, and `hubApiUrl`, https://www.50hertz.com/xspProxy/api/,
which robots.txt does not forbid (its Disallow lines for all agents are
/admin/, /cdn/, /DesktopModules/, /Portals/ and other DNN system folders;
there is no line for /xspProxy/ or /api/, no rule naming AI crawlers, and
Crawl-delay 5 is set for msnbot and Slurp only). The browser's own sequence
is followed: read the page, POST the page's anonymous `loginDto` to
auth/Login for a session cookie (no account, no key: it is the token every
visitor's browser posts), then POST newsItems/Get for the newest items.
Three requests per run, two seconds apart. The article text arrives inline
with the listing, so fetching a document makes no further request.

Not fetched: files under /cdn/ (pictures and attached PDFs), because
robots.txt forbids /cdn/. An item's text is therefore the article body only.

Date: `publishStartDate` when the editor set one, otherwise `dateCreated`.
For items published at once the two fall on the same day as the release
(checked against the same joint releases on amprion.net and transnetbw.de:
1 December and 10 December 2026). `dateModified` is never used.

Filter. The module returns everything, including what the Medien page hides:
about seven items in ten are "Projektmeldung" (line projects, information
markets, substations), the rest press releases on construction, offshore
connections, bonds and ratings. An item is kept when its title names a
market-design subject (grid-connection procedure and requests from storage
and data centres, redispatch and congestion, balancing and system services,
reserves and the capacity market, storage, network charges, bidding zones,
consultations). Project notices and construction words remove an item unless
one of the central subjects is named.

Left out, and why:
  * /de/Vertragspartner/Netzkunden/Netzanschluss : the standing page on the
    connection procedure. It carries dated "Update (27.04.2026)" notes on new
    versions of the Reifegradverfahren description inside its running text,
    not a listing; the documents themselves are on netztransparenz.de.
  * /de/Vertragspartner/Systemdienstleistungen/ (Netzreserve, black-start
    tender, market-based reactive power): undated standing pages.
  * Network development plan releases and all project news.
"""
from __future__ import annotations

import html as html_mod
import json
import re
import time
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable,
                  get_with_retry, html_to_text, MAX_CONTENT_CHARS)

INSTITUTION = "50Hertz"
DOCUMENT_TYPE = "TSO"

NEWS_PAGE = "https://www.50hertz.com/de/Medien/"
PERMITTED_HUB = "https://www.50hertz.com/xspProxy/"   # the one API path robots.txt leaves open
PAGE_SIZE = 40          # about three months of items; the answer is ~20 kB per item
PAUSE = 2.0
ARCHIVE_PAGE_SIZE = 50
ARCHIVE_MAX_PAGES = 12  # about four years; a longer window needs a deliberate change
MODULE_RE = re.compile(r"moduleContext_\d+\s*=\s*(\{.*?\});", re.S)

# Subjects that are market design whatever else the title says.
_STRONG = re.compile(
    r"reifegrad|netzanschluss(verfahren|antr|anfrag|begehr|kapazit|paket)|anschlussanfrag|"
    r"redispatch|engpassmanagement|countertrading|regelenergie|regelleistung|regelreserve|"
    r"systemdienstleistung|momentanreserve|blindleistung|schwarzstart|kapazitätsreserve|"
    r"netzreserve|kapazitätsm(arkt|echanism)|strommarkt|marktdesign|gebotszone|preiszone|"
    r"netzentgelt|marktgestützt|nutzen statt abregeln|bilanzkreis|ausgleichsenergie|"
    r"abschaltbare lasten|zuschaltbare lasten|reservestärkung|kraftwerksstrategie|"
    r"versorgungssicherheit|systemstabilität|bidding zone|capacity market", re.I)
# Subjects that are market design unless the item is plainly a project notice.
_WEAK = re.compile(
    r"netzanschlüsse|großverbrauch|rechenzentr|batterie|speicher|flexibilit|kapazitäten|"
    r"ausschreibung|marktabfrage|interessenbekundung|umlage|reserve|studie|gutachten|"
    r"positionspapier|stellungnahme|konsultation|stromsystem|intraday|day-ahead|"
    r"kapazitätsberechnung|lastmanagement|engp[aä]ss", re.I)
_NOT_MARKET = re.compile(
    r"suedostlink|südostlink|nordostlink|suedwestlink|ostwestlink|ostwind|ost-\d|offshore|"
    r"windpark|leitung\b|netzverstärkung|freileitung|erdkabel|kabeldiagonale|kabelvertikale|"
    r"trasse|korridor|abschnitt|vorhaben \d|baustell|baustart|baubeginn|baufortschritt|"
    r"spatenstich|richtfest|inbetriebnahme|geht ans netz|planfeststell|genehmigung|"
    r"umspannwerk|schaltanlage|konverter|infomarkt|infomärkt|infoletter|sprechstunde|"
    r"bürger|netzentwicklungsplan|szenariorahmen|bundesbedarfsplan|nachhaltigkeitsbericht|"
    r"geschäftsbericht|geschäftsjahr|geschäftsführ|aufsichtsrat|anleihe|green bond|rating|"
    r"kapitalerhöhung|eurogrid|betriebsstandort|auftrag", re.I)
_PROJECT_CATEGORY = "projektmeldung"

_BODIES: dict[str, str] = {}


def _iso_date(raw) -> str | None:
    try:
        return datetime.fromisoformat(str(raw)).date().isoformat() if raw else None
    except ValueError:
        return None


def _keep(title: str, is_project: bool) -> bool:
    if _STRONG.search(title):
        return True
    if is_project or _NOT_MARKET.search(title):
        return False
    return bool(_WEAK.search(title))


def _text(fragment: str) -> str:
    return html_to_text(BeautifulSoup(html_mod.unescape(fragment or ""), "html.parser"))


def _open_hub(session) -> dict:
    """Read the news page and open the anonymous session the module's API needs."""
    r = get_with_retry(session, NEWS_PAGE, timeout=45)
    context = None
    for m in MODULE_RE.finditer(r.text):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("hubApiUrl") and data.get("loginDto"):
            context = data
            break
    if not context:
        raise CollectorError(f"No LotesNewsXSP moduleContext found on {NEWS_PAGE}")
    hub = str(context["hubApiUrl"])
    if not hub.startswith(PERMITTED_HUB):
        # The module has been moved to a path robots.txt may forbid (its other
        # address is under /DesktopModules/). Stop: the route needs a new look.
        raise CollectorError(f"50Hertz news API moved to {hub}: check robots.txt before reading")

    time.sleep(PAUSE)
    login = session.post(urljoin(hub, "auth/Login"), json=context["loginDto"], timeout=30)
    if login.status_code in (403, 429) or login.status_code >= 500:
        raise UpstreamUnavailable(f"50Hertz news login refused: HTTP {login.status_code}")
    if not login.ok:
        raise CollectorError(f"50Hertz news login failed: HTTP {login.status_code}")
    return context


def _page(session, context: dict, page: int, size: int) -> list[dict]:
    time.sleep(PAUSE)
    resp = session.post(urljoin(str(context["hubApiUrl"]), "newsItems/Get"), json={
        "contains": "", "page": page, "pageSize": size, "descending": True,
        "type": 0, "clientId": context.get("clientId"),
        "includeDefaultCategory": False, "languageTag": "de-DE",
        "showPublished": True, "showUnpublished": False,
    }, timeout=90)
    if resp.status_code in (403, 429) or resp.status_code >= 500:
        raise UpstreamUnavailable(f"50Hertz news list refused: HTTP {resp.status_code}")
    if not resp.ok:
        raise CollectorError(f"50Hertz news list failed: HTTP {resp.status_code}")
    try:
        return ((resp.json() or {}).get("data") or {}).get("items") or []
    except ValueError:
        raise UpstreamUnavailable("50Hertz news list is not JSON")


def _item_date(item: dict) -> str | None:
    return _iso_date(item.get("publishStartDate")) or _iso_date(item.get("dateCreated"))


def _candidates(context: dict, items: list[dict]) -> tuple[int, list[Candidate]]:
    details = str(context.get("detailsPageUrl") or "https://www.50hertz.com/de/News/Details")
    out: list[Candidate] = []
    seen = 0
    for item in items:
        first = (item.get("newsContentList") or [{}])[0] or {}
        title = " ".join(html_mod.unescape(str(first.get("title") or "")).split())
        news_id = item.get("id")
        if not title or news_id is None:
            continue
        seen += 1
        categories = str(item.get("newsCategoriesText") or "").lower()
        if not _keep(title, _PROJECT_CATEGORY in categories):
            continue
        sid = f"fiftyhertz-{news_id}"
        _BODIES[sid] = "\n\n".join(
            p for p in (_text(first.get("summary")), _text(first.get("content"))) if p)
        out.append(Candidate(sid, title, _item_date(item), f"{details.rstrip('/')}/{news_id}"))
    return seen, out


def discover(session):
    context = _open_hub(session)
    items = _page(session, context, 1, PAGE_SIZE)
    if not items:
        raise CollectorError("50Hertz news list is empty: request shape changed")
    seen, found = _candidates(context, items)
    if not seen:
        raise CollectorError("50Hertz news items carry no title: response shape changed")
    if not found:
        raise QuietRun(f"No market-design title among the {seen} newest 50Hertz news items",
                       seen=seen)
    return NEWS_PAGE, found


def discover_archive(session, start: str, end: str):
    """Backfill: the same newsItems/Get call, newest first, page after page
    (50 items, about 1 MB each) until a whole page is older than `start`.
    A year is about 130 items, so 2026 takes three pages. The list is ordered
    by creation while the date used is the publication start where one is
    set, so the stop looks at the whole page, not at one item. Same filter
    and source_ids as discover(); the texts are kept for fetch_content."""
    context = _open_hub(session)
    found: dict[str, Candidate] = {}
    for page in range(1, ARCHIVE_MAX_PAGES + 1):
        items = _page(session, context, page, ARCHIVE_PAGE_SIZE)
        if not items:
            if page == 1:
                raise CollectorError("50Hertz news list is empty: request shape changed")
            break
        _, kept = _candidates(context, items)
        for c in kept:
            if c.publication_date and start <= c.publication_date <= end:
                found.setdefault(c.source_id, c)
        dates = [d for d in map(_item_date, items) if d]
        if (dates and max(dates) < start) or len(items) < ARCHIVE_PAGE_SIZE:
            break
    return NEWS_PAGE, list(found.values())


def fetch_content(session, candidate: Candidate) -> str:
    body = _BODIES.get(candidate.source_id, "")
    if not body:
        # The article page itself is built by script, so there is no second
        # route to the text: the listing has to be read first.
        discover(session)
        body = _BODIES.get(candidate.source_id, "")
    if len(body) < 100:
        raise CollectorError(f"50Hertz news item has no text: {candidate.url}")
    return f"{candidate.title}\n\n{body}"[:MAX_CONTENT_CHARS]
