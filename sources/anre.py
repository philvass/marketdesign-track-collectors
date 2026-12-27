"""ANRE — Autoritatea Națională de Reglementare în Domeniul Energiei, the
Romanian energy regulator.

Discovery: two category feeds of the regulator's WordPress site, whose
robots.txt forbids only the admin folder:

1. Documente de discuție / Energie electrică: the draft orders and decisions
   ANRE puts to public consultation (market rules, tariff methodologies,
   licensing, prosumer settlement, supply regulations).
2. Comunicări publice: press releases and announcements, where adopted orders
   are explained and procedures such as the designation of suppliers of last
   resort are opened.

The feeds carry the full text of each post, so no article page is fetched;
the documents attached to a post are listed by name and address at the end
of the record but not downloaded. Romanian is the only edition.

ANRE also regulates gas and heat. Posts filed only under gas or heat are
dropped, as are examination notices for electricians and installers, weekly
settlement figures and the withdrawal of individual licences.

The server leaves the intermediate certificate out of its TLS chain; see HOST
below for how that is handled without switching verification off.

Not read: the order and decision search on spv.anre.ro, an application rather
than a list.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  completed_ca_bundle,
                  html_to_text, MAX_CONTENT_CHARS)

INSTITUTION = "ANRE (Romania)"
DOCUMENT_TYPE = "REGULATOR"

FEEDS = ("https://anre.ro/category/documente-de-discutie/energie-electrica/feed/",
         "https://anre.ro/category/comunicari-publice/feed/")
# anre.ro sends its own certificate without the intermediate one (certSIGN Web
# CA G2), so every run from the day this adapter was added until 27 Dec 2026
# failed verification and was reported as "unreachable": 128 runs, no document.
# The chain is completed from the address the certificate names; verification
# stays on. See core.completed_ca_bundle.
HOST = "anre.ro"
MAX_ITEMS = 20
_NS = {"content": "http://purl.org/rss/1.0/modules/content/"}

_OTHER_CATEGORY = {"gaze naturale", "energie termica", "instalatori", "electricieni"}
_DROP = re.compile(
    r"examen|sesiune\w* (?:toamna|primavara|primăvara)|instalator|electrician|sume decontate|"
    r"retrage\w* licen|gaze naturale|energi\w+ termic|"
    # the regulator's own purchases and housekeeping, seen in the 2026 archive
    r"subscrip[tț]ii|firewal|medicina muncii|buletin informativ|^(?:anun[tțţ] )?achizi[tțţ]i|consultarea pie[tțţ]ei|^servicii |"
    # agendas, reporting reminders and notices with no rule in them
    r"[sșş]edin[tțţ]a\w* (?:extraordinar[aă] )?a? ?comitetului|lista coduri|indisponibil|tentativ\w+ de fraud|"
    r"^inform\w+ (?:privind|cu privire)|^anun[tțţ] privind (?:raportarea|[iî]ntocmirea)|"
    r"organizarea (?:dezbaterii|[iî]nt[aâ]lnirii)|hidrogen|cooperarea|parteneriat|ac[tțţ]iuni de control", re.I)

# The backfill is deliberately narrower than the live run (27 Dec 2026: Romania is
# not where European market design is decided, so only what bears on the market's
# rules is sent): connection and licensing, flexibility, prosumers and energy
# communities, network tariffs and the transmission plan, the market operator and
# organised markets, supplier of last resort, smart metering and meter data.
_ARCHIVE_KEEP = re.compile(
    r"racord|licen[tțţ]|flexibilit|prosumator|comunit[aă][tțţ]\w+ de energie|"
    r"tarif\w* de transport|servicii\w* de sistem|re[tțţ]elei electrice de transport|transelectrica|"
    r"operatorul\w* desemnat|pie[tțţ]\w+ organizate|participare la pie[tțţ]|ultim[aă] instan[tțţ][aă]|"
    r"contoare|garan[tțţ]iei financiare|surselor de energie distribuite|compensare cantitativ", re.I)

# The power exchange's full name contains "gaze naturale"; it must not make a
# text about the electricity forward market look like a gas text.
_OPCOM = re.compile(r"operatorul pie[tțţ]ei de energie electric[aă] [sșş]i de gaze naturale", re.I)

_BODY: dict[str, str] = {}


def _text(html: str) -> str:
    soup = BeautifulSoup(html or "", "html.parser")
    docs = []
    for a in soup.find_all("a", href=True):
        if re.search(r"\.(pdf|docx?|xlsx?|zip)(\?|$)", a["href"], re.I):
            docs.append(f"- {' '.join(a.get_text(' ', strip=True).split())}: {a['href']}")
    text = html_to_text(soup)
    if docs:
        text += "\n\nDocumente atașate (attached documents, not downloaded):\n" + "\n".join(docs)
    return text


def _read_feed(session, url, found) -> tuple[int, str | None]:
    """Add the feed page's kept items to `found`; return (items seen, oldest date seen)."""
    r = get_with_retry(session, url, timeout=45, verify=completed_ca_bundle(HOST, session))
    root = ET.fromstring(r.content)
    seen, oldest = 0, None
    for item in root.findall(".//item"):
        seen += 1
        try:
            when = parsedate_to_datetime(item.findtext("pubDate") or "").date().isoformat()
        except (TypeError, ValueError):
            when = None
        if when and (oldest is None or when < oldest):
            oldest = when
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        post = re.search(r"[?&]p=(\d+)", item.findtext("guid") or "")
        if not title or not link or not post:
            continue
        cats = {(c.text or "").strip().lower() for c in item.findall("category")}
        if cats & _OTHER_CATEGORY and "energie electrica" not in cats:
            continue
        if _DROP.search(_OPCOM.sub("", title)) and "energie electrica" not in cats:
            continue
        sid = f"anre-{post.group(1)}"
        if sid in found:
            continue
        _BODY[sid] = _text(item.findtext("content:encoded", default="", namespaces=_NS)
                           or item.findtext("description") or "")
        found[sid] = Candidate(sid, title, when, link)
    return seen, oldest


def discover(session):
    found: dict[str, Candidate] = {}
    errors = []
    seen_items = 0
    for feed in FEEDS:
        try:
            seen_items += _read_feed(session, feed, found)[0]
        except (CollectorError, ET.ParseError) as exc:
            errors.append(f"{feed}: {exc}")
            continue
    if not seen_items:
        if errors and all("GET failed" in e for e in errors):
            raise UpstreamUnavailable("ANRE feeds unreachable: " + " | ".join(errors)[:300])
        raise CollectorError("ANRE feeds carried no items: format changed. "
                             + " | ".join(errors)[:300])
    if not found:
        raise QuietRun("No electricity item in the ANRE feeds this run")
    items = sorted(found.values(), key=lambda c: c.publication_date or "", reverse=True)
    return " + ".join(FEEDS), items[:MAX_ITEMS]


def fetch_content(session, candidate: Candidate) -> str:
    body = _BODY.get(candidate.source_id, "").strip()
    text = f"{candidate.title}\n\n{body}"
    if len(body) < 100:
        # A post that is only a title and an attachment: read the page itself.
        r = get_with_retry(session, candidate.url, timeout=45, verify=completed_ca_bundle(HOST, session))
        soup = BeautifulSoup(r.text, "html.parser")
        main = soup.select_one("article") or soup.select_one("main") or soup
        text = f"{candidate.title}\n\n{_text(str(main))}"
    if len(text) < 200:
        raise CollectorError(f"ANRE post yielded too little text: {candidate.url}")
    return text[:MAX_CONTENT_CHARS]


MAX_ARCHIVE_PAGES = 60


def discover_archive(session, start, end):
    """Every kept item published from `start` to `end`: the same two feeds,
    read page by page (WordPress serves older posts at ?paged=N) until a page's
    oldest item is before `start` or the feed runs out."""
    import time
    found: dict[str, Candidate] = {}
    lo, hi = str(start)[:10], str(end)[:10]        # backfill.py passes ISO strings
    for feed in FEEDS:
        for page in range(1, MAX_ARCHIVE_PAGES + 1):
            try:
                seen, oldest = _read_feed(session, feed if page == 1 else f"{feed}?paged={page}", found)
            except CollectorError as exc:
                if page > 1 and "404" in str(exc):      # past the last page
                    break
                raise
            except ET.ParseError:
                break
            if not seen or (oldest and oldest < lo):
                break
            time.sleep(1.0)
    items = [c for c in found.values() if c.publication_date and lo <= c.publication_date <= hi
             and _ARCHIVE_KEEP.search(c.title)]
    return " + ".join(FEEDS), sorted(items, key=lambda c: c.publication_date)

