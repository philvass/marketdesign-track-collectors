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

What one candidate is: one proceeding at one dated step. Proceedings updated
in the last LOOKBACK_DAYS days are listed (the API's `aktualisiert` filter,
used only to find them, never as a date), narrowed to electricity, and for
each the main steps are read (positions DIP marks `gang`: bill, readings,
committee recommendation, Bundesrat passages). The publication date is the
date of the newest such step, or the promulgation date
(`verkuendungsdatum`) once the law is in the Bundesgesetzblatt: both are
DIP's own dated fields. The source_id is the proceeding id plus that date,
so a law appears again, as a new document, when it reaches its next step
(tabled, first reading, committee recommendation, adopted, Bundesrat,
promulgated) and not when DIP merely files a motion or corrects a record.
One id per proceeding would have been overwritten at each step on the TRACK
side, losing the earlier document an event already cites.

Content: stage, initiator, consent requirement, promulgation and entry into
force, DIP's abstract, the chronology of main steps with document numbers
and links, then the text of the newest printed paper of the proceeding's
main steps (the bill, later the committee's recommendation and report) as
far as the size limit allows. The Bundesgesetzblatt page is linked, not read.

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

_CACHE: dict[str, dict] = {}       # source_id -> {"vorgang", "steps", "stage", "date"}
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


def _steps(session, vorgang_id: str) -> list[dict]:
    """The main steps of a proceeding (DIP's `gang` positions), oldest first."""
    rows = _paged(session, "vorgangsposition", {"f.vorgang": vorgang_id}, 3)
    steps = [p for p in rows if p.get("gang") and p.get("datum")]
    steps.sort(key=lambda p: p["datum"])            # stable: keeps DIP's order within a day
    return steps


def _stage(v: dict, steps: list[dict]) -> tuple[str, str | None]:
    """(label, ISO date) of the newest stage, from DIP's own dated fields."""
    last = steps[-1] if steps else None
    last_date = last["datum"] if last else None
    promulgated = sorted(
        (p for p in (v.get("verkuendung") or []) if p.get("verkuendungsdatum")),
        key=lambda p: p["verkuendungsdatum"])
    if promulgated and (not last_date or promulgated[-1]["verkuendungsdatum"] >= last_date):
        p = promulgated[-1]
        return f"Verkündet ({p.get('fundstelle') or 'Bundesgesetzblatt'})", p["verkuendungsdatum"]
    if last:
        label = v.get("beratungsstand")
        if not label:                # ordinances carry no stage: name the step itself
            tenor = "; ".join(b.get("beschlusstenor") or ""
                              for b in last.get("beschlussfassung") or []).strip("; ")
            label = f"{last.get('vorgangsposition')} ({last.get('zuordnung')})" + (
                f": {tenor}" if tenor else "")
        return label, last_date
    return v.get("beratungsstand") or v.get("vorgangstyp") or "", v.get("datum")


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
        steps = _steps(session, str(v["id"]))
        label, when = _stage(v, steps)
        when = when if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(when or "")) else None
        sid = f"de_law-{v['id']}-{when or 'undated'}"
        _CACHE[sid] = {"vorgang": v, "steps": steps, "stage": label, "date": when}
        title = _clean_title(v.get("titel"))
        found.append(Candidate(sid, f"{title} – {label}" if label else title, when,
                               f"{PORTAL}{v['id']}"))
    if not found:
        raise QuietRun(
            f"No electricity act among the {len(listed)} bills and ordinances DIP updated "
            f"in the last {LOOKBACK_DAYS} days", seen=len(listed))
    return f"{API}/vorgang?f.vorgangstyp=Gesetzgebung&f.vorgangstyp=Rechtsverordnung", found


def _plain(raw: str) -> str:
    text = re.sub(r"<br\s*/?>", "\n", str(raw or ""), flags=re.I)
    text = html_mod.unescape(re.sub(r"<[^>]+>", "", text))
    lines = (" ".join(line.split()) for line in text.splitlines())
    return "\n".join(line for line in lines if line)


def _de(iso: str | None) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", str(iso or ""))
    return f"{m.group(3)}.{m.group(2)}.{m.group(1)}" if m else str(iso or "")


def fetch_content(session, candidate: Candidate) -> str:
    entry = _CACHE.get(candidate.source_id)
    if entry is None:                 # called without discover(): rebuild from the id
        vid = candidate.source_id.split("-")[1]
        v = _api(session, f"vorgang/{vid}")
        steps = _steps(session, vid)
        label, when = _stage(v, steps)
        entry = {"vorgang": v, "steps": steps, "stage": label, "date": when}
    v, steps = entry["vorgang"], entry["steps"]

    head = [_clean_title(v.get("titel")),
            f"Vorgang: {v.get('vorgangstyp')}, {v.get('wahlperiode')}. Wahlperiode, "
            f"DIP-ID {v.get('id')}" + (f", GESTA {v['gesta']}" if v.get("gesta") else ""),
            f"Stand: {entry['stage']} ({_de(entry['date'])})"]
    if v.get("initiative"):
        head.append("Initiative: " + ", ".join(v["initiative"]))
    if v.get("zustimmungsbeduerftigkeit"):
        head.append("Zustimmungsbedürftigkeit: " + "; ".join(v["zustimmungsbeduerftigkeit"]))
    for p in v.get("verkuendung") or []:
        head.append(f"Verkündung: {p.get('einleitungstext') or 'Gesetz'} vom "
                    f"{_de(p.get('ausfertigungsdatum'))}, {p.get('fundstelle')}, verkündet am "
                    f"{_de(p.get('verkuendungsdatum'))} {p.get('pdf_url') or ''}".rstrip())
    for p in v.get("inkrafttreten") or []:
        head.append(f"Inkrafttreten: {_de(p.get('datum'))}"
                    + (f" ({p['erlaeuterung']})" if p.get("erlaeuterung") else ""))
    parts = ["\n".join(head)]

    abstract = _plain(v.get("abstract"))
    if abstract:
        parts.append("Inhalt (Parlamentsdokumentation):\n" + abstract)

    lines = []
    for p in steps:
        f = p.get("fundstelle") or {}
        kind = "Drucksache" if f.get("dokumentart") == "Drucksache" else "Plenarprotokoll"
        tenor = "; ".join(b.get("beschlusstenor") or ""
                          for b in p.get("beschlussfassung") or []).strip("; ")
        note = _plain(p.get("abstract")).replace("\n", " ")[:300]
        lines.append(
            f"{_de(p.get('datum'))} {p.get('zuordnung')}: {p.get('vorgangsposition')}"
            + (f", {f.get('herausgeber') or ''}-{kind} {f['dokumentnummer']}"
               if f.get("dokumentnummer") else "")
            + (f" - {tenor}" if tenor else "") + (f" - {note}" if note else "")
            + (f" {f['pdf_url']}" if f.get("pdf_url") else ""))
    if lines:
        parts.append("Gang des Verfahrens:\n" + "\n".join(lines))

    text = "\n\n".join(parts)
    # The newest printed paper among the main steps: the bill, later the
    # committee's recommendation and report. Plenary records are not papers.
    paper = next((p["fundstelle"] for p in reversed(steps)
                  if (p.get("fundstelle") or {}).get("dokumentart") == "Drucksache"
                  and p["fundstelle"].get("id")), None)
    room = MAX_CONTENT_CHARS - len(text) - 200
    if paper and room > 2000:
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
