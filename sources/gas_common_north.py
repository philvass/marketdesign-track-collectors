"""Gas vocabulary for the languages sources/gas_common.py does not cover.

gas_common.py tests titles in English, German and French. The adapters for
the Nordic and Baltic regulators and for the energy ministries read Danish,
Swedish, Finnish, Estonian, Latvian, Lithuanian, Dutch, Italian, Spanish and
Polish, and import their tests from here; REGION still comes from
gas_common.py.

  names_gas_local(text)   the text names natural gas or LNG in one of those
                          languages (or in English or German, which several
                          of these sites also use).
  is_local_noise(text)    statistics, price commentary, reporting reminders,
                          household and corporate items: never a rule change.

A word counts only when it STARTS with the gas stem, optionally after
"natur-", "bio-" and the like. That is what keeps out the compounds for
greenhouse gas, which in every one of these languages end in the stem
(drivhusgas, växthusgas, kasvuhoonegaas, Treibhausgas, broeikasgas), and
words that merely contain it (magasin, Pegasus).

Hydrogen alone is not gas: the stems below do not include it, so a hydrogen
item passes only when its title also names gas.
"""
from __future__ import annotations

import re

GAS_LOCAL = re.compile(
    r"\bLNG\b|\bGNL\b|"
    # Danish, Swedish, Norwegian, German, English
    r"\b(natur|bionatur|bio|jord|erd|flüssig)?gas(?!t\b|ten\b|tro|tvrij|tland|tarbeid|oline|olie\b|turbin|kraftwerk)\w*|"
    # Dutch
    r"\baardgas\w*|\bgroen gas\b|vulgraad|vuldoel\w*|Groningenveld|"
    # Finnish
    r"\b(maa|bio)?kaasu\w*|"
    # Estonian
    r"\b(maa|bio)?gaas\w*|"
    # Latvian, Lithuanian
    r"\b(dabas|bio)?gāz\w*|\bduj\w+|"
    # Polish
    r"\bgaz(u|owi|em|ie|y|ów|om|ami|ach|ow\w+|ociąg\w*|oport\w*)?\b|"
    # Spanish
    r"\bgasista\w*|\bgasoducto\w*|\bregasific\w+|\bhidrocarburos\b|\bbiometano\b|"
    # Italian
    r"\brigassific\w+|\bmetanodott\w+|\bstoccaggi\w*", re.I)

# Climate and product subjects that use the same word.
_NOT_GAS = re.compile(
    r"gas(es)? de efecto invernadero|gas(es)? fluorados?|gas serra|gas fluorurat\w+|f-gas\w*|"
    r"gaz\w* cieplarnian\w+|siltumnīcefekta gāz\w+|greenhouse gas(es)?|"
    r"gas- und dampf\w*|gasolin\w*|gasóleo\w*|gasolio", re.I)

NOISE_LOCAL = re.compile(
    # Danish
    r"gaspriser|gasforbrug\w*|gasproduktion\w*|statistik\w*|ledig\w* stilling\w*|"
    # Swedish
    r"läget på|veckorapport|rapportera in|dags för|uppgifter om energiföretag\w*|"
    # Estonian
    r"ülevaade|aruanne|kokkuvõte|börsihin\w*|hinnad langesid|arutavad|"
    # Latvian
    r"apskats|patēriņš|karjeras|"
    # Dutch
    r"aardbeving\w*|schade\w*|versterking\w*|bewoners|"
    # Polish
    # ("konkurs" is left to the Polish adapter: in Danish it is the supplier-
    # of-last-resort product, which is a rule.)
    r"maksymalna cena detaliczna|nabór wniosków|szczyt\w*|spotkani\w*|"
    # Spanish
    r"premios?|ayudas|subvenci\w+|bases reguladoras|convocatoria|"
    # German (Swiss federal news)
    r"reservekraftwerk\w*|watt d.or|benchmark|dashboard|\bapp\b|arbeitsbesuch|traf in|"
    # English
    r"statistics|privacy notice|successful projects", re.I)


def names_gas_local(text: str) -> bool:
    """The text names natural gas or LNG, not a greenhouse or fluorinated gas."""
    return bool(GAS_LOCAL.search(_NOT_GAS.sub(" ", text or "")))


def is_local_noise(text: str) -> bool:
    return bool(NOISE_LOCAL.search(text or ""))
