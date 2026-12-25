"""German federal legislation on electricity — Bundestag DIP proceedings.

Route read: the API of DIP, the joint documentation system of Bundestag and
Bundesrat (https://search.dip.bundestag.de/api/v1). DIP keeps one record per
legislative proceeding (`vorgang`): a bill or an ordinance from the day it
is sent to the Bundesrat or tabled in the Bundestag, through the readings in
both chambers, to promulgation in the Bundesgesetzblatt. Each record carries
its current stage (`beratungsstand`), an abstract written by the
parliamentary documentation service, the subject area, descriptors, and the
dated steps (`vorgangsposition`) with the printed paper or plenary record of
each. The text of every printed paper is served by the same API
(`drucksache-text`). This is the only open route found that covers German
energy law-making as a whole: government bills, Bundesrat bills, the
committee recommendation, adoption, Bundesrat consent, promulgation, and
ordinances that need the consent of the Bundestag or the Bundesrat.

Access: the API needs a key. The Bundestag prints one for general use on
its API help page, https://dip.bundestag.de/über-dip/hilfe/api ("Der
zunächst bis Ende Mai 2027 gültige API-Key lautet: ..."; the page calls it
"der öffentliche API-Key" and offers a personal ten-year key by e-mail to
parlamentsdokumentation@bundestag.de for those who want one). That published
key is the fallback here; DIP_API_KEY in the environment overrides it. When
the Bundestag replaces the key (it has done so each spring), the API answers
401 and this adapter says so: read the new key off the help page and set
DIP_API_KEY or PUBLIC_KEY. The key in the portal's own /dip-config.js is the
web application's, not the public one, and is not used. Neither
search.dip.bundestag.de nor dip.bundestag.de serves a robots.txt (404 and
the application shell respectively); the terms of use linked from the help
page allow reading through the API. Requests are spaced one second apart.

What one candidate is: one proceeding at one dated step that changes what a
reader knows. The steps kept are: the bill or ordinance introduced (the
first printed paper; for a Bundesrat bill also its tabling in the
Bundestag), the committee's recommendation and report, adoption by the
Bundestag (third reading or final vote; for an ordinance the plenary
decision), the Bundesrat's final passage (consent, no mediation committee,
objection; for an ordinance its decision), and promulgation. First
readings, the Bundesrat's first-round opinion, referrals and filed motions
are shown in the chronology but do not make a document. The publication
date is the date of the step, or the promulgation date
(`verkuendungsdatum`): both are DIP's own dated fields. The source_id is
the proceeding id plus that date, and the title names the step. One id per
proceeding would have been overwritten at each step on the TRACK side,
losing the earlier document an event already cites.

Live discovery lists proceedings updated in the last LOOKBACK_DAYS days (the
API's `aktualisiert` filter, used only to find them, never as a date) and
returns the newest step of each. discover_archive(session, start, end)
returns every step dated in the window, for the backfill: it lists
proceedings whose newest position is no older than ARCHIVE_LEAD_DAYS before
the window (promulgation follows the last parliamentary step by days or
weeks and is not itself a position).

Content describes the step as it stood on its date: the step, initiator,
consent requirement, DIP's abstract (without the committee's part before
the committee reported), the chronology up to that date, promulgation and
entry into force only once promulgated, then the text of the paper that
belongs to the step (the bill for the introduction, the committee's
recommendation and report for the committee step, the adoption and the
promulgation, the Bundesrat's decision paper for its passage) as far as the
size limit allows. The Bundesgesetzblatt page is linked, not read.

Filter. Kept: `Gesetzgebung` and `Rechtsverordnung` proceedings that are
filed under the subject area "Energie" or whose title names electricity,
and whose title or descriptors name electricity-market law (EnWG, EEG,
WindSeeG, KWKG, capacity and security of supply, network charges, grid
connection, storage, redispatch, Energiesicherungsgesetz, electricity
price and tax relief, Energiefinanzierungsgesetz ...). Descriptors are read
because energy law is often changed by a rider in an unrelated act. Left
out by title: building energy and heating law, energy efficiency and
labelling, mobility and fuels, emissions trading, nuclear waste, coal-region
aid, energy statistics, gas-only acts (the gas monitor has its own sources).
Left out by initiator and stage: bills from a single parliamentary group
until they are adopted (in practice opposition bills; a bill signed by
several groups, the usual form of a coalition bill, is kept from the
start), and proceedings that ended without a law (rejected, not introduced,
declared settled, withdrawn). Parliamentary questions, motions and reports
are other proceeding types and are never requested.

Not read, and why (tested 25 December 2026):
- Bundesrat (bundesrat.de): robots.txt allows /SharedDocs/ and the RSS feed
  with Crawl-delay 30, but DIP already carries every Bundesrat paper and
  plenary decision, with text, so it would add nothing.
- Bundesgesetzblatt (recht.bund.de): robots.txt allows the site with
  Crawl-delay 30. A page answered 403 in an earlier test and 200 in this
  one. Not relied on: DIP records the promulgation (issue number, date,
  link) within days, and the adopted text is the committee version already
  read here.
- The ministry (BMWE, bundeswirtschaftsministerium.de): its robots.txt
  disallows everything but /Redaktion/, /Navigation/ and /Thema/ and names
  GPTBot and ClaudeBot as unwelcome. Nothing reads it. Its draft bills
  before cabinet (Referentenentwürfe) and its consultations of the Länder
  and associations therefore stay outside the monitor: a bill is first seen
  here when the cabinet has adopted it and sent it to the Bundesrat.
"""
from __future__ import annotations

import html as html_mod
import os
import re
import time
from datetime import date, timedelta

from core import (QuietRun, Candidate, CollectorError, UpstreamUnavailable, get_with_retry,
                  MAX_CONTENT_CHARS)

INSTITUTION = "German federal legislation (Bundestag, Bundesrat, Bundesgesetzblatt)"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 14

API = "https://search.dip.bundestag.de/api/v1"
PORTAL = "https://dip.bundestag.de/vorgang/-/"     # the portal resolves a proceeding by id
HELP_PAGE = "https://dip.bundestag.de/über-dip/hilfe/api"
# Printed on HELP_PAGE as the public key, "zunächst bis Ende Mai 2027 gültig".
PUBLIC_KEY = "R2BZaee.DjdCyihKZMf8AOjtScubP2EVydegzjmBIQ"

LOOKBACK_DAYS = 30
TYPES = ("Gesetzgebung", "Rechtsverordnung")
MAX_PAGES = 6                 # 100 proceedings a page; a month is about 150
MAX_ITEMS = 40
ARCHIVE_LEAD_DAYS = 90
ARCHIVE_MAX_PAGES = 40
PAUSE = 1.0

# Title or descriptor names electricity-market law.
_ELECTRICITY = re.compile(
    r"\bstrom|elektrizit|energiewirtschafts|energierechtlich|\bEnWG\b|"
    r"erneuerbaren? energien|erneuerbare-energien|\bEEG\b|windenergie|wind-?see|solar|"
    r"photovolta|biomasse|kraft-wärme|\bKWKG?\b|kraftwerk|kapazität|versorgungssicherheit|"
    r"netzentgelt|netzanschluss|netzausbau|übertragungsnetz|verteilernetz|netzbetreiber|"
    r"bundesbedarfsplan|energieleitungsausbau|\bNABEG\b|stromspeicher|energiespeicher|"
    r"batteriespeicher|redispatch|flexibilität|energiesicherung|\bEnSiG\b|"
    r"marktstammdaten|messstellen|energiefinanzierung|\bEnFG\b|regelenergie|"
    r"systemstabilität|kohleverstromung|anreizregulierung|herkunftsnachweis", re.I)
# The title itself is plainly about electricity: beats the exclusions below.
_CORE = re.compile(
    r"\bstrom|elektrizit|energiewirtschafts|\bEnWG\b|erneuerbaren? energien|"
    r"erneuerbare-energien|\bEEG\b|kraft-wärme|kapazität|netzanschluss|netzentgelt", re.I)
_NOT_MARKET = re.compile(
    r"gebäudeenergie|wärmeplanung|wärmebereich|wärmenetz|heizkosten|heizung|"
    r"energieeffizienz|energieverbrauchskennzeichnung|ökodesign|elektromobilität|"
    r"ladesäule|kraftstoff|brennstoffemission|emissionshandel|entsorgungsfonds|endlager|"
    r"standortauswahl|atomgesetz|strukturstärkung|kohleregion|haushaltsgesetz|"
    r"haushaltsbegleit|energiestatisti|hohe-see-einbringung|gasreserve|gasspeicher|"
    r"\bgas- und wärme|kohlenwasserstoff|kohlendioxid|geotherm|wärmepumpe|"
    r"wärmeversorgung", re.I)
_SINGLE_GROUP = re.compile(r"^(Fraktion|Gruppe)\b")
_ADOPTED = re.compile(
    r"^(Verabschiedet|Verkündet|Bundesrat hat|Im Vermittlungsverfahren|"
    r"Vermittlungsvorschlag|Angenommen|Zustimmung)", re.I)
_DEAD = re.compile(
    r"^(Abgelehnt|Einbringung abgelehnt|Für erledigt erklärt|Erledigt|Zurückgezogen|"
    r"Für nichtig erklärt|Nicht ausgefertigt)", re.I)

_CACHE: dict[str, dict] = {}       # source_id -> {"vorgang", "rows", "stone"}
_last_call = [0.0]


def _key() -> str:
    return (os.getenv("DIP_API_KEY") or "").strip() or PUBLIC_KEY


def _api(session, path: str, params: dict | None = None) -> dict:
    wait = PAUSE - (time.monotonic() - _last_call[0])
    if wait > 0:
        time.sleep(wait)
    try:
        r = get_with_retry(session, f"{API}/{path}", timeout=60, params=params or {},
                           headers={"Authorization": f"ApiKey {_key()}",
                                    "Accept": "application/json"})
    except UpstreamUnavailable:
        raise
    except CollectorError as exc:
        if "401" in str(exc):
            raise CollectorError(
                "DIP refused the API key (401). The Bundestag replaces its public key "
                f"about once a year: read the current one on {HELP_PAGE} and set "
                "DIP_API_KEY (or PUBLIC_KEY in sources/de_law.py)") from None
        raise
    finally:
        _last_call[0] = time.monotonic()
    try:
        data = r.json()
    except ValueError:
        raise UpstreamUnavailable(f"DIP API returned no JSON for {path}") from None
    if not isinstance(data, dict):
        raise CollectorError(f"DIP API returned an unexpected shape for {path}")
    return data


def _paged(session, path: str, params: dict, max_pages: int) -> list[dict]:
    out: list[dict] = []
    cursor = None
    for _ in range(max_pages):
        data = _api(session, path, {**params, **({"cursor": cursor} if cursor else {})})
        docs = data.get("documents")
        if docs is None:
            raise CollectorError(f"DIP API answer for {path} has no 'documents': format changed")
        out.extend(docs)
        nxt = data.get("cursor")
        if not docs or not nxt or nxt == cursor or len(out) >= int(data.get("numFound") or 0):
            break
        cursor = nxt
    return out


def _clean_title(raw: str) -> str:
    return " ".join(str(raw or "").split()).lstrip(". ").strip()


def in_scope(v: dict) -> bool:
    """The filter, on one `vorgang` record as the list endpoint returns it."""
    title = _clean_title(v.get("titel"))
    if not title:
        return False
    stage = v.get("beratungsstand") or ""
    if _DEAD.search(stage):
        return False
    if not ("Energie" in (v.get("sachgebiet") or []) or _CORE.search(title)):
        return False
    names = " | ".join(str(d.get("name") or "") for d in (v.get("deskriptor") or []))
    if not _ELECTRICITY.search(f"{title} | {names}"):
        return False
    if _NOT_MARKET.search(title) and not _CORE.search(title):
        return False
    initiators = v.get("initiative") or []
    if (len(initiators) == 1 and _SINGLE_GROUP.search(initiators[0])
            and not _ADOPTED.search(stage)):
        return False
    return True


def _positions(session, vorgang_id: str) -> list[dict]:
    """Every dated position of a proceeding, oldest first."""
    rows = [p for p in _paged(session, "vorgangsposition", {"f.vorgang": vorgang_id}, 3)
            if p.get("datum")]
    rows.sort(key=lambda p: p["datum"])             # stable: keeps DIP's order within a day
    return rows


def _tenor(p: dict) -> str:
    return "; ".join(b.get("beschlusstenor") or ""
                     for b in p.get("beschlussfassung") or []).strip("; ")


def _is_paper(p: dict) -> bool:
    return (p.get("fundstelle") or {}).get("dokumentart") == "Drucksache"


_INTRO = {"Gesetzentwurf", "Gesetzesantrag", "Verordnung"}
_PROCEDURAL = re.compile(r"überweisung|zurückverweisung|ausschusszuweisung|absetzung|"
                         r"vertagung|einbringung", re.I)


def _kind(p: dict, ordinance: bool) -> str | None:
    """Which of the reported steps a `gang` position is, or None."""
    name = str(p.get("vorgangsposition") or "")
    house = p.get("zuordnung")
    if name in _INTRO and _is_paper(p):
        return None if p["fundstelle"].get("drucksachetyp") == "Berichtigung" else "intro"
    if name.startswith("Beschlussempfehlung") and house == "BT":
        return "committee"
    if re.search(r"vermittlung|einspruch", name, re.I):
        return "bundesrat"
    if _is_paper(p):
        return None
    if house == "BT" and (name.startswith("3. Beratung") or "Schlussabstimmung" in name):
        return "adoption"
    if house == "BR" and name.startswith("2. Durchgang"):
        return "bundesrat"
    if ordinance and name in ("Beratung", "BR-Sitzung") and not _PROCEDURAL.search(_tenor(p)):
        return "adoption" if house == "BT" else "bundesrat"
    return None


def _label(p: dict) -> str:
    name = str(p.get("vorgangsposition") or "")
    f = p.get("fundstelle") or {}
    if _is_paper(p):
        return f"{name} ({f.get('herausgeber') or p.get('zuordnung')}-Drucksache " \
               f"{f.get('dokumentnummer')})"
    house = {"BT": "Bundestag", "BR": "Bundesrat"}.get(p.get("zuordnung"), "")
    tenor = _tenor(p)
    return f"{name} im {house}".replace("BR-Sitzung im Bundesrat", "Sitzung des Bundesrates") \
        + (f": {tenor}" if tenor else "")


def _milestones(v: dict, rows: list[dict]) -> list[dict]:
    """The reported steps of a proceeding, oldest first, one per date.

    Each is {"date", "label", "kind", "pos"} with `pos` the DIP position (None
    for promulgation). Dates are DIP's own: the position's `datum`, or
    `verkuendungsdatum`.
    """
    ordinance = v.get("vorgangstyp") == "Rechtsverordnung"
    stones: dict[str, dict] = {}
    seen_intro: set[str] = set()
    for p in rows:
        if not p.get("gang"):
            continue
        kind = _kind(p, ordinance)
        if not kind:
            continue
        if kind == "intro":
            # The first paper, and a Bundesrat bill's tabling in the Bundestag;
            # not the Bundestag copy of a government bill already reported.
            house = p.get("zuordnung")
            first = not seen_intro
            from_bundesrat = (house == "BT" and "BT" not in seen_intro and any(
                r.get("vorgangsposition") == "Gesetzesantrag" for r in rows))
            seen_intro.add(house)
            if not (first or from_bundesrat):
                continue
        stones[p["datum"]] = {"date": p["datum"], "label": _label(p), "kind": kind, "pos": p}
    for p in v.get("verkuendung") or []:
        when = p.get("verkuendungsdatum")
        if when:
            stones[when] = {"date": when, "kind": "promulgation", "pos": None,
                            "label": f"Verkündet ({p.get('fundstelle') or 'Bundesgesetzblatt'})"}
    return [stones[k] for k in sorted(stones)
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", k)]


def _candidate(v: dict, rows: list[dict], stone: dict) -> Candidate:
    sid = f"de_law-{v['id']}-{stone['date']}"
    _CACHE[sid] = {"vorgang": v, "rows": rows, "stone": stone}
    return Candidate(sid, f"{_clean_title(v.get('titel'))} – {stone['label']}",
                     stone["date"], f"{PORTAL}{v['id']}")


def discover(session):
    since = (date.today() - timedelta(days=LOOKBACK_DAYS)).isoformat() + "T00:00:00"
    listed = _paged(session, "vorgang",
                    {"f.vorgangstyp": list(TYPES), "f.aktualisiert.start": since}, MAX_PAGES)
    if not listed:
        raise CollectorError(
            f"DIP listed no legislative proceeding updated in {LOOKBACK_DAYS} days: "
            "the query no longer works")
    kept = [v for v in listed if v.get("id") and in_scope(v)]
    kept.sort(key=lambda v: v.get("datum") or "", reverse=True)
    found: list[Candidate] = []
    for v in kept[:MAX_ITEMS]:
        rows = _positions(session, str(v["id"]))
        stones = _milestones(v, rows)
        if stones:
            found.append(_candidate(v, rows, stones[-1]))
    if not found:
        raise QuietRun(
            f"No electricity act among the {len(listed)} bills and ordinances DIP updated "
            f"in the last {LOOKBACK_DAYS} days", seen=len(listed))
    return f"{API}/vorgang?f.vorgangstyp=Gesetzgebung&f.vorgangstyp=Rechtsverordnung", found


def discover_archive(session, start: str, end: str):
    """Every reported step dated in [start, end], for backfill.py."""
    lead = (date.fromisoformat(start) - timedelta(days=ARCHIVE_LEAD_DAYS)).isoformat()
    listed = _paged(session, "vorgang",
                    {"f.vorgangstyp": list(TYPES), "f.datum.start": lead}, ARCHIVE_MAX_PAGES)
    found: list[Candidate] = []
    for v in listed:
        # A proceeding that began after the window has no step in it.
        if not v.get("id") or not in_scope(v):
            continue
        rows = _positions(session, str(v["id"]))
        for stone in _milestones(v, rows):
            if start <= stone["date"] <= end:
                found.append(_candidate(v, rows, stone))
    found.sort(key=lambda c: (c.publication_date, c.source_id))
    return (f"{API}/vorgang?f.vorgangstyp=Gesetzgebung&f.vorgangstyp=Rechtsverordnung"
            f"&f.datum.start={lead}", found)


def _plain(raw: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", str(raw or ""), flags=re.I)
    text = html_mod.unescape(re.sub(r"<[^>]+>", "", text))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def _de(iso: str | None) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m.group(3)}.{m.group(2)}.{m.group(1)}" if m else str(iso or "")


def _paper_for(stone: dict, rows: list[dict]) -> dict | None:
    """The printed paper that belongs to a step (its `fundstelle`)."""
    pos, when = stone["pos"], stone["date"]
    if pos is not None and _is_paper(pos):
        return pos["fundstelle"]
    past = [p for p in rows if p["datum"] <= when and _is_paper(p)
            and (p.get("fundstelle") or {}).get("id")]
    if stone["kind"] == "bundesrat":
        # The Bundesrat prints its decision the same day.
        for p in reversed(past):
            if (p["datum"] == when and p.get("zuordnung") == "BR"
                    and p.get("vorgangsposition") == "Beschlussdrucksache"):
                return p["fundstelle"]
    main = [p for p in past if p.get("gang")
            and p["fundstelle"].get("drucksachetyp") != "Berichtigung"]
    return main[-1]["fundstelle"] if main else None


def fetch_content(session, candidate: Candidate) -> str:
    entry = _CACHE.get(candidate.source_id)
    if entry is None:                 # called without discovery: rebuild from the id
        m = re.fullmatch(r"de_law-(\d+)-(\d{4}-\d{2}-\d{2})", candidate.source_id)
        if not m:
            raise CollectorError(f"Not a de_law source id: {candidate.source_id}")
        v = _api(session, f"vorgang/{m.group(1)}")
        rows = _positions(session, m.group(1))
        stone = next((s for s in _milestones(v, rows) if s["date"] == m.group(2)), None)
        if stone is None:
            raise CollectorError(f"DIP no longer shows a step on {m.group(2)} for "
                                 f"proceeding {m.group(1)}")
        entry = {"vorgang": v, "rows": rows, "stone": stone}
    v, rows, stone = entry["vorgang"], entry["rows"], entry["stone"]
    when = stone["date"]
    promulgated = [p for p in v.get("verkuendung") or []
                   if (p.get("verkuendungsdatum") or "9999") <= when]

    head = [_clean_title(v.get("titel")),
            f"Vorgang: {v.get('vorgangstyp')}, {v.get('wahlperiode')}. Wahlperiode, "
            f"DIP-ID {v.get('id')}" + (f", GESTA {v['gesta']}" if v.get("gesta") else ""),
            f"Schritt: {stone['label']} ({_de(when)})"]
    if v.get("initiative"):
        head.append("Initiative: " + ", ".join(v["initiative"]))
    consent = [z for z in v.get("zustimmungsbeduerftigkeit") or []
               if promulgated or "Verkündung" not in z]
    if consent:
        head.append("Zustimmungsbedürftigkeit: " + "; ".join(consent))
    for p in promulgated:
        head.append(f"Verkündung: {p.get('einleitungstext') or 'Gesetz'} vom "
                    f"{_de(p.get('ausfertigungsdatum'))}, {p.get('fundstelle')}, verkündet am "
                    f"{_de(p.get('verkuendungsdatum'))} {p.get('pdf_url') or ''}".rstrip())
    if promulgated:
        for p in v.get("inkrafttreten") or []:
            head.append(f"Inkrafttreten: {_de(p.get('datum'))}"
                        + (f" ({p['erlaeuterung']})" if p.get("erlaeuterung") else ""))
    parts = ["\n".join(head)]

    abstract = _plain(v.get("abstract"))
    reported = any(p["datum"] <= when and p.get("zuordnung") == "BT"
                   and str(p.get("vorgangsposition") or "").startswith("Beschlussempfehlung")
                   for p in rows)
    if not reported:                  # DIP appends the committee's changes to the abstract
        abstract = re.split(r"\n?Beschlussempfehlung des Ausschusses", abstract)[0].strip()
    if abstract:
        parts.append("Inhalt (Parlamentsdokumentation):\n" + abstract)

    lines = []
    for p in rows:
        if not p.get("gang") or p["datum"] > when:
            continue
        f = p.get("fundstelle") or {}
        kind = "Drucksache" if _is_paper(p) else "Plenarprotokoll"
        tenor = _tenor(p)
        note = _plain(p.get("abstract")).replace("\n", " ")[:300]
        lines.append(
            f"{_de(p.get('datum'))} {p.get('zuordnung')}: {p.get('vorgangsposition')}"
            + (f", {f.get('herausgeber') or ''}-{kind} {f['dokumentnummer']}"
               if f.get("dokumentnummer") else "")
            + (f" - {tenor}" if tenor else "") + (f" - {note}" if note else "")
            + (f" {f['pdf_url']}" if f.get("pdf_url") else ""))
    for p in promulgated:
        lines.append(f"{_de(p.get('verkuendungsdatum'))} Verkündung, {p.get('fundstelle')}")
    if lines:
        parts.append(f"Gang des Verfahrens bis {_de(when)}:\n" + "\n".join(lines))

    text = "\n\n".join(parts)
    paper = _paper_for(stone, rows)
    room = MAX_CONTENT_CHARS - len(text) - 200
    if paper and paper.get("id") and room > 2000:
        try:
            body = str(_api(session, f"drucksache-text/{paper['id']}").get("text") or "")
        except CollectorError:
            body = ""                 # the record without the paper is still a document
        body = "\n".join(line.rstrip() for line in body.splitlines() if line.strip())
        if body:
            text += (f"\n\nWortlaut {paper.get('herausgeber') or ''}-Drucksache "
                     f"{paper.get('dokumentnummer')} ({paper.get('drucksachetyp')}, "
                     f"{_de(paper.get('datum'))}), Anfang:\n" + body[:room])
    return text[:MAX_CONTENT_CHARS]
