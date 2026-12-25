"""Amprion (German TSO, west and south-west) — press releases and position papers.

The monitor reads the four German TSOs' joint platforms (netztransparenz.de
and regelleistung.net, adapter `german_tsos`) but not their own sites. This
adapter reads two listings of amprion.net:

  1. Press releases, https://www.amprion.net/Presse/Pressemitteilungen/ :
     one server-rendered page holding every release of the current year (161
     on 25 December 2026). Each entry is a `div.mol--press-release` with a
     `<time datetime>` (the release date, the same day the article prints at
     its head), a headline, a one-line summary and a link to
     /Presse/Presse-Detailseite_<number>.html. The text is the article page.
  2. Statements and position papers ("Stellungnahmen und Positionspapiere"),
     the table on https://www.amprion.net/Politik/ : Amprion's and the four
     TSOs' joint submissions on draft laws and to BNetzA consultations
     (network-charge reform "AgNes", storage and feed-in charges, the
     grid-connection package, the capacity and reserve laws, EEG and KWKG).
     Each row carries `data-date`, the date the listing itself gives the
     paper, taken here as the publication day (the date inside the PDF file
     name is usually some days or weeks earlier and looks like the drafting
     date, so it is not used), a title, a short summary and one PDF. The
     text is the summary and the PDF. This is where the TSO's market-design
     positions are; the press listing has few of them.

robots.txt: amprion.net has none (the address answers 404 with the site's
error page), so nothing is forbidden and no crawl delay is set. Requests are
spaced by a second and a half all the same, and a run makes two listing
requests plus one per document fetched.

Filter. The press listing is mostly line construction, road closures,
helicopter inspections, bonds and ratings; the table also holds statements on
building codes, forestry, nature protection and offshore wind law. An entry is
kept when its headline (for press releases: headline and summary line) names a
market-design subject: grid-connection procedure and requests from storage and
data centres, redispatch and congestion, balancing and system services
(Momentanreserve, reactive power, black start), reserves and the capacity
market, storage, network charges, bidding zones, market reports and
consultations. Construction words remove an entry unless one of the central
subjects is named. The pages declare no charset in the HTTP header, so they
are parsed from bytes (UTF-8 by the page's own meta tag). Statements older
than 400 days are not returned.

Left out, and why:
  * Network development plan releases and all project news: grid planning and
    construction, not market rules.
  * /Strommarkt/ topic pages (Marktplattform: Momentanreserve, Blindleistung,
    Schwarzstartfähigkeit, Kapazitätsreserve, Netzreserve; Nationales
    Engpassmanagement; Netzkunden/Netzanschluss). They are undated standing
    pages which mostly point to netztransparenz.de for the rules and news;
    there is no dated listing of announcements on them. The folder address
    /Strommarkt/ itself answers 403 "Zugriff verweigert" (a folder without an
    index page, not a challenge) and is not requested.
  * /Publikationen/Fachpublikationen/ : expert reports and journal articles
    (2026: an opinion on efficiency instruments in TSO regulation, a Consentec
    report on procuring "Systembooster" capacity as a system service). The
    table gives the year only, so no publication date can be stated; it is
    not read.
  * /Presse/Pressearchiv/ (earlier years) and /Investor-Relations/.
"""
from __future__ import annotations

import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin, quote

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, get_with_retry, extract_pdf_text,
                  html_to_text, slugify, MAX_CONTENT_CHARS)

INSTITUTION = "Amprion"
DOCUMENT_TYPE = "TSO"

PRESS = "https://www.amprion.net/Presse/Pressemitteilungen/"
POSITIONS = "https://www.amprion.net/Politik/"
PAUSE = 1.5
WINDOW_DAYS = 400             # the statements table goes back to 2019

_MONTHS = {"januar": 1, "februar": 2, "märz": 3, "april": 4, "mai": 5, "juni": 6, "juli": 7,
           "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12}
_DETAIL = re.compile(r"Presse-Detailseite_(\d+)\.html")

# Subjects that are market design whatever else the entry says.
_STRONG = re.compile(
    r"reifegrad|netzanschluss(verfahren|antr|anfrag|begehr|kapazit|paket|prozess)|"
    r"netzanschlüsse|anschlussanfrag|redispatch|engpassmanagement|countertrading|regelenergie|"
    r"regelleistung|regelreserve|systemdienstleistung|momentanreserve|blindleistung|"
    r"schwarzstart|kapazitätsreserve|netzreserve|kapazitätsm(arkt|echanism)|strommarkt|"
    r"marktdesign|systemmarkt|gebotszone|preiszone|netzentgelt|\bagnes\b|kostenwälzung|"
    r"marktgestützt|nutzen statt abregeln|bilanzkreis|ausgleichsenergie|abschaltbare lasten|"
    r"reservestärkung|\brestg\b|stromvkg|bereitstellung neuer kapazitäten|kraftwerksstrategie|"
    r"versorgungssicherheit|systemstabilität|systembooster|grid tariffs|electricity bills|"
    r"bidding zone|capacity m(arket|echanism)", re.I)
# Subjects that are market design unless the entry is plainly a project notice.
_WEAK = re.compile(
    r"netzanschluss|großverbrauch|rechenzentr|batterie|speicher|flexibilit|"
    r"ausschreibung|marktabfrage|interessenbekundung|umlage|reserve|studie|gutachten|"
    r"marktbericht|intraday|day-ahead|kapazitätsberechnung|lastmanagement|konsultation|"
    r"\bkwkg?\b|kraft-wärme-kopplung|\beeg\b|energiewirtschaftsrecht|\benwg\b|"
    r"renewable energy frame ?work", re.I)
_NOT_MARKET = re.compile(
    r"ultranet|korridor|rhein-main-link|a-nord|windader|balwin|dolwin|borwin|offshore|windpark|"
    r"windenergie[- ]auf[- ]see|windseeg|leitungsbau|freileitung|erdkabel|trasse|baustell|baustart|"
    r"baubeginn|bauarbeiten|spatenstich|richtfest|grundsteinlegung|inbetriebnahme|"
    r"planfeststell|umspannanlage|schaltanlage|konverter|sperrung|helikopter|schwertransport|"
    r"infomarkt|infomärkt|bürger|netzentwicklungsplan|szenariorahmen|nachhaltigkeitsbericht|"
    r"geschäftsjahr|halbjahr|geschäftsführ|aufsichtsrat|anleihe|rating|kredit|"
    r"milliardenauftrag|betriebsstandort|bauordnung|forstgesetz|denkmalschutz|raumordnung|"
    r"landesentwicklungsplan|wahlperiode", re.I)

_SUMMARIES: dict[str, str] = {}


def _keep(text: str) -> bool:
    if _STRONG.search(text):
        return True
    return bool(_WEAK.search(text)) and not _NOT_MARKET.search(text)


def _german_date(raw: str) -> str | None:
    m = re.search(r"(\d{1,2})\.\s*([A-Za-zäÄ]+)\s+(\d{4})", raw or "")
    month = _MONTHS.get(m.group(2).lower()) if m else None
    if not month:
        return None
    return f"{m.group(3)}-{month:02d}-{int(m.group(1)):02d}"


def _clean(node) -> str:
    return " ".join(node.get_text(" ", strip=True).replace("­", "").split()) if node else ""


def _press(session) -> tuple[int, list[Candidate]]:
    r = get_with_retry(session, PRESS, timeout=60)
    soup = BeautifulSoup(r.content, "html.parser")
    entries = soup.select("div.mol--press-release")
    if not entries:
        raise CollectorError("Amprion press page lists no release: markup changed")
    out: list[Candidate] = []
    for entry in entries:
        link = entry.select_one("a[href]")
        m = _DETAIL.search(link["href"]) if link else None
        headline = _clean(entry.select_one(".mol--press-release__headline"))
        if not m or not headline:
            continue
        summary = _clean(entry.select_one(".mol--press-release__text"))
        if not _keep(f"{headline} {summary}"):
            continue
        when = entry.select_one("time[datetime]")
        day = (when.get("datetime") or "")[:10] if when else ""
        sid = f"amprion-pm-{m.group(1)}"
        # Headlines are often a bare label ("Abschluss des ersten
        # Reifegradverfahrens"); the summary line says what happened.
        title = headline if len(headline) > 70 or not summary else f"{headline}: {summary}"
        out.append(Candidate(sid, title[:300],
                             day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None,
                             urljoin(PRESS, link["href"])))
    return len(entries), out


def _positions(session, oldest: str) -> tuple[int, list[Candidate]]:
    r = get_with_retry(session, POSITIONS, timeout=60)
    soup = BeautifulSoup(r.content, "html.parser")
    rows = soup.select("tr[data-date]")
    if not rows:
        raise CollectorError("Amprion statements table not found on /Politik/: markup changed")
    out: list[Candidate] = []
    for row in rows:
        link = row.select_one('a[href$=".pdf"], a[href$=".PDF"]')
        title = _clean(row.select_one(".org-statements__title"))
        if not link or not title or not _keep(title):
            continue
        day = _german_date(row.get("data-date") or "")
        if day and day < oldest:
            continue
        name = link["href"].rsplit("/", 1)[-1].rsplit(".", 1)[0]
        sid = f"amprion-pos-{slugify(name, 90)}"
        _SUMMARIES[sid] = _clean(row.select_one(".org-statements__description-full-text")
                                 or row.select_one(".org-statements__description"))
        out.append(Candidate(sid, title[:300], day,
                             urljoin(POSITIONS, quote(link["href"], safe=":/?&=%"))))
    return len(rows), out


def _both(session, oldest: str) -> tuple[int, list[Candidate]]:
    seen = 0
    found: dict[str, Candidate] = {}
    errors: list[CollectorError] = []
    for n, listing in enumerate((_press, lambda s: _positions(s, oldest))):
        if n:
            time.sleep(PAUSE)
        try:
            count, items = listing(session)
        except CollectorError as exc:
            errors.append(exc)
            continue
        seen += count
        for c in items:
            found.setdefault(c.source_id, c)
    if len(errors) == 2 or (errors and not found):
        raise errors[0]
    return seen, list(found.values())


def discover(session):
    seen, found = _both(session, (date.today() - timedelta(days=WINDOW_DAYS)).isoformat())
    if not found:
        raise QuietRun(f"No market-design title among {seen} Amprion releases and statements",
                       seen=seen)
    return PRESS, found


def discover_archive(session, start: str, end: str):
    """Backfill: the two listings already hold the past. The press page carries
    every release of the current calendar year (earlier years sit in
    /Presse/Pressearchiv/, which is not read, so a window that starts before
    1 January of the running year gets no press releases for that part); the
    /Politik/ table goes back to 2019 and is cut by `start` instead of the
    400-day limit. Same filter and source_ids as discover()."""
    _, found = _both(session, start)
    return PRESS, [c for c in found
                   if c.publication_date and start <= c.publication_date <= end]


def fetch_content(session, candidate: Candidate) -> str:
    time.sleep(PAUSE)
    if candidate.source_id.startswith("amprion-pos-"):
        r = get_with_retry(session, candidate.url, timeout=90)
        text = extract_pdf_text(r.content)
        if not text.strip():
            raise CollectorError(f"Amprion paper yielded no text: {candidate.url}")
        head = [candidate.title, _SUMMARIES.get(candidate.source_id, "")]
        return "\n\n".join(p for p in head + [text] if p)[:MAX_CONTENT_CHARS]

    r = get_with_retry(session, candidate.url, timeout=45)
    soup = BeautifulSoup(r.content, "html.parser")
    body = soup.select_one("main .press-wrapper") or soup.select_one("main article")
    text = html_to_text(body) if body else ""
    # The article ends with the press officers' names and telephone numbers.
    text = re.split(r"\n(?:Kontakt für Medienanfragen|Pressekontakt|Seite teilen)", text)[0].strip()
    if len(text) < 200:
        raise CollectorError(f"Amprion press page yielded no text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]
