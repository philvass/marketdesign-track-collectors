"""French energy ministry (DGEC), oil — public consultations on draft decrees
and orders about petroleum products, strategic stocks and fuel mandates.

The oil counterpart of sources/fr_gov.py, on the same route: the "Energies et
climat" section of consultations-publiques.developpement-durable.gouv.fr,
where French law requires draft regulatory texts to be put to the public
before signature. robots.txt allows everything but the editing area and asks
for one second between requests, which is observed. The three newest pages of
the section are read (24 consultations); the date is the day the consultation
opened.

What appears here for oil: the decrees and orders on the strategic stock
obligation of operators (the obligation that CPSSP and SAGESS carry out),
the incentive tax on renewable energy in transport (TIRUERT, formerly TIRIB)
and its successor mechanism, the characteristics of fuels allowed on sale
(the fuel specification orders: E10, B10, B100, HVO), sustainability
criteria for biofuels, and refinery or depot rules of general application.
Energy-savings certificates name fuels constantly (they are levied on fuel
sellers) and are not oil-market rules; they are dropped.

Not covered: the ministry's own site (ecologie.gouv.fr) has no dated oil
rule stream, and CPSSP and SAGESS publish no rules, only their yearly
storage tenders and corporate reports.
"""
from __future__ import annotations

import re
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from core import Candidate, CollectorError, QuietRun, get_with_retry
from sources import fr_gov as _fr
from sources.oil_common import REGION  # noqa: F401
from sources.oil_common_eu import clean, names_oil

INSTITUTION = "French Ministry for Energy (DGEC), oil"
DOCUMENT_TYPE = "GOVERNMENT"
MAX_AGE_DAYS = 7

BASE = _fr.BASE
SECTION = _fr.SECTION
PAGES = (0, 8, 16)
_ARTICLE = re.compile(r"-a(\d+)\.html")
_OPENED = re.compile(r"Consultation du (\d{2})/(\d{2})/(\d{4})")
_NOT_OIL = re.compile(
    r"certificats d.économies d.énergie|fiches? d.opérations? standardisée|label bas.carbone|"
    r"score environnemental|Natura 2000|installations? nucléaires?|déchets", re.I)


def discover(session):
    found: dict[str, Candidate] = {}
    cards_seen = 0
    for n, start in enumerate(PAGES):
        if n:
            time.sleep(1.2)      # robots.txt: Crawl-Delay 1
        url = SECTION if not start else f"{SECTION}?lang=fr&debut_listearticles={start}"
        try:
            r = get_with_retry(session, url, timeout=45)
        except CollectorError:
            if not n:
                raise
            break
        for card in BeautifulSoup(r.text, "html.parser").select("div.item-liste-articles"):
            a = card.select_one("a.fr-card__link[href]")
            m = _ARTICLE.search(a["href"]) if a else None
            if not m:
                continue
            cards_seen += 1
            title = clean(a.get_text(" ", strip=True))
            if _NOT_OIL.search(title) or not names_oil(title, "fr"):
                continue
            when = card.select_one(".dateart")
            d = _OPENED.search(when.get_text(" ", strip=True)) if when else None
            sid = f"oil-fr-gov-consultation-{m.group(1)}"
            found.setdefault(sid, Candidate(
                sid, title[0].upper() + title[1:],
                f"{d.group(3)}-{d.group(2)}-{d.group(1)}" if d else None,
                urljoin(BASE, a["href"])))
    if not cards_seen:
        raise CollectorError("French consultation site listed no consultations: markup changed")
    if not found:
        raise QuietRun(
            f"No oil or fuel text among the {cards_seen} newest energy and climate consultations",
            seen=cards_seen)
    return SECTION, list(found.values())


# The consultation page is the same whatever its subject.
fetch_content = _fr.fetch_content
