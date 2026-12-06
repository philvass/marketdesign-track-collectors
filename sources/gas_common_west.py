"""Extra vocabulary for the gas adapters of western and southern regulators.

sources/gas_common.py carries the English, German and French terms. This
module adds Italian, Spanish, Dutch, Portuguese and Greek, and the two
filters every national-regulator gas adapter needs because a regulator's
listing mixes market rules with supervision of single companies:

  names_gas_west(title)   the title names gas in one of the nine languages
                          (greenhouse gases, bottled gas and road fuels
                          removed first).
  is_retail(title)        retail and consumer items: regulated end-user
                          prices, switching figures, vulnerable-customer
                          schemes, safety prosecutions.
  is_single_licence(t)    the grant, transfer or withdrawal of one company's
                          licence.

Greek is matched on text with the accents removed and lower-cased: pass it
through norm_el() first, or call names_gas_el().
"""
from __future__ import annotations

import re
import unicodedata

from sources.gas_common import GAS, _NOT_GAS, is_noise

# Not the gas market: bottled gas, road fuels, climate gases.
_NOT_GAS_WEST = re.compile(
    r"gas(es)? (de )?(efecto )?invernadero|gas(es)? com efeito de estufa|gas serra|"
    r"broeikasgas\w*|gás de garrafa|gas de botija|garrafas?|\bGPL\b|\bGLP\b|butano|propano|"
    r"gasolin\w*|gasóleo|gasolio|carburant\w*|combust[íi]ve\w*", re.I)

GAS_WEST = re.compile(
    r"\b("
    # Italian
    r"gas naturale|gnl\b|rigassifica\w*|stoccaggi\w*|snam|biometano|metanodott\w*|"
    r"psv\b|punto di scambio virtuale|"
    # Spanish
    r"gas natural|gasista\w*|gasoducto\w*|regasifica\w*|enag[áa]s|mibgas|mermas|"
    r"almacenamiento\w* subterr[áa]neo\w*|plantas? de gnl|"
    # Dutch
    r"aardgas\w*|gasnet\w*|gastransport\w*|gasopslag\w*|gasunie|gts\b|gaswet|"
    r"groen gas|gaskwaliteit|ttf\b|"
    # Portuguese
    r"g[áa]s\b|gases\b|gasodut\w*|regaseifica\w*|armazenamento subterr[âa]neo|"
    r"pdirg|pdird-g|rnt?g[n]?\b|mibg[áa]s"
    r")", re.I)

RETAIL = re.compile(
    r"\b(switch\w*|disconnect\w*|vulnerab\w*|household\w*|consumers?\b|customer protection|"
    r"price cap\b.*\b(household|domestic)|regulated (gas )?(tariff|price)|supply price control|"
    r"\(supply\)|gas supply\b|last resort supply|convict\w*|prosecut\w*|safety|carbon monoxide|"
    # Italian
    r"clienti (finali )?(domestici|vulnerabili)|vulnerabilit\w+|bonus (social\w+|gas)|"
    r"condizioni economiche di fornitura|vendita al dettaglio|venditori al dettaglio|"
    r"mercat\w+ al dettaglio|servizi di vendita|abilitati alla vendita|sistema indennitario|"
    r"qualità commerciale|morosit\w+|"
    # Spanish
    r"minorista\w*|tarifa de [úu]ltimo recurso|\btur\b|consumidor\w*|"
    # Dutch
    r"kleinverbruikers?|consument\w*|leveringsvoorwaarden|nepvergelijkers?|"
    # Portuguese
    r"consumidor\w*|tarifa social|mudança de comercializador)\b", re.I)

SINGLE_LICENCE = re.compile(
    r"\b(licen[cs]e (application|granted|grant|revocation|transfer)|"
    r"leveringsvergunning\w*|vergunning\w*|"
    r"autorizzazione alla vendita|"
    r"licencia de comercializaci[óo]n|"
    r"licen[çc]a de comercializa[çc][ãa]o)\b", re.I)

# Greek, matched on norm_el() output.
GAS_EL = re.compile(
    r"φυσικ\w+ αερι|αεριου|\bεσφα\b|εσμφα|δεσφα|\bεδα\b|enaon|hengas|\bυφα\b|\blng\b|"
    r"βιομεθαν|αγωγ\w+ (tap|igb)|\bασφα\b|βαθμιδ\w+ αεριου")


def norm_el(text: str) -> str:
    """Lower-case with the accents removed, the form the Greek patterns expect."""
    plain = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in plain if unicodedata.category(c) != "Mn").lower().replace("’", "'")


def names_gas_west(title: str) -> bool:
    """The title is about gas, in any of the languages read, and is not noise."""
    cleaned = _NOT_GAS_WEST.sub(" ", _NOT_GAS.sub(" ", title or ""))
    return bool(GAS.search(cleaned) or GAS_WEST.search(cleaned)) and not is_noise(title or "")


def names_gas_el(text: str) -> bool:
    return bool(GAS_EL.search(norm_el(text)))


def is_retail(title: str) -> bool:
    return bool(RETAIL.search(title or ""))


def is_single_licence(title: str) -> bool:
    return bool(SINGLE_LICENCE.search(title or ""))
