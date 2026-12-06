"""Gas vocabulary for the central and south-east European regulators.

sources/gas_common.py names gas in English, German and French. The adapters
for E-Control's neighbours read Czech, Slovak, Polish, Hungarian, Croatian,
Slovenian, Romanian and Bulgarian titles, so the words for gas, and for the
things a gas adapter must not carry (household notices, statistics, licences
of single companies), are collected here, one pattern per language.

  names_gas(lang, text)   the text names natural gas in that language
  is_routine(lang, text)  the text is a consumer notice, a statistic or an
                          individual licence, in that language or in the
                          shared NOISE list of gas_common

Word boundaries matter: Polish "magazyn", Croatian "disciplina" and
"bioplinsko", Romanian "înmagazinare" all contain the letters of the word for
gas without being about it.
"""
from __future__ import annotations

import re

from sources.gas_common import REGION, is_noise  # noqa: F401

GAS_WORDS = {
    "cs": r"\bplyn\w*|\bplynáren\w*|NET4GAS|zásobník\w* plynu|přepravní soustav\w*|\bLNG\b|biometan\w*",
    "sk": r"\bplyn\w*|\bplynáren\w*|eustream|\bSPP\b|zásobník\w* plynu|prepravn\w+ sie[tť]\w*|\bLNG\b|biometán\w*",
    "pl": r"\bgaz(u|em|ie|y|ów|ow\w+|ociąg\w*)?\b|paliw\w* gazow\w*|GAZ-SYSTEM|\bLNG\b|"
          r"system\w* przesyłow\w+ gaz\w*|zapas\w+ obowiązkow\w+ gazu",
    "hu": r"földgáz\w*|\bgáz\w*|\bLNG\b|\bFGSZ\b|betárol\w*",
    "hr": r"\bplin\w*|\bUPP\b|\bLNG\b|Plinacro",
    "sl": r"\bplin\w*|zemeljsk\w+ plin\w*|\bLNG\b|\bUZP\b",
    "ro": r"\bgaze(lor)?\b|\bgaz\w*\b|\bGNL\b|Transgaz|\bSNT\b",
    "bg": r"природ\w+ газ|\bгаз\w*|\w*газ\b|газопренос\w*|газохранилищ\w*|втечнен\w*|\bLNG\b",
}

ROUTINE_WORDS = {
    "cs": r"webinář|seminář|konferenc|Měsíční spotřeba|Čtvrtletní zpráva|Naplněnost zásobníků|"
          r"spotřebovaly|statisti|vzory šablon|vykazování dat|výběrové řízení|volné místo|"
          r"dotazník|varuje před|podvod",
    "sk": r"konferenc|seminár|stretnutie|rokovanie s|členom Regulačnej rady|správa o činnosti|"
          r"slogan|veľvyslan",
    "pl": r"zmian\w* sprzedawcy|średni\w+ cen\w+|sprawozdani\w+|konferencj|webinar|warsztat|"
          r"koncesj\w+|zaświadczeni\w+|gwarancj\w+ pochodzenia|raport ACER|Akcelerator",
    "hu": r"engedélyesek listája|adatai\b|földgázmérleg|készletszint|adatszolgáltatás|statiszti|"
          r"konferenci|nevezték ki|delegáci|verseny\b|származási garanci|megújuló gáz|üzemanyag|"
          r"piacmonitoring|elszámoló ár",
    "hr": r"krajnjim kupcima|krajnje kupce|krajnjih kupaca|kućanstv|^poziv za sjednicu|radionic|"
          r"hrvatskog radija|godišnji skup|registra stanovništva",
    "sl": r"gospodinjsk\w+ odjemalc\w+|primerjalnik|statisti|poročilo o stanju|razpis\w* za delovno|"
          r"konferenc|delavnic",
    "ro": r"examen|sesiune\w* (toamna|toamnă|primavara|primăvara)|instalator\w*|electrician\w*|"
          r"sume decontate|retrage licen\w+|plânger\w+|adeverin\w+|ședinț\w+ comitetului|"
          r"şedinț\w+ comitetului",
    "bg": r"(издаване|прекратяване|продължаване|изменение) на (срока на )?лицензи\w+|бизнес план\w*|битови клиенти|жалб\w+|образци на заявления|"
          r"открито заседание",
}

_GAS = {k: re.compile(v, re.I) for k, v in GAS_WORDS.items()}
_ROUTINE = {k: re.compile(v, re.I) for k, v in ROUTINE_WORDS.items()}


def names_gas(lang: str, text: str) -> bool:
    return bool(_GAS[lang].search(text or ""))


def is_routine(lang: str, text: str) -> bool:
    return bool(_ROUTINE[lang].search(text or "")) or is_noise(text or "")
