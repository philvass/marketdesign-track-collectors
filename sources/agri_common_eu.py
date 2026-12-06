"""European vocabulary for the agriculture adapters (agri_*).

Not a source. agri_common.py holds the English vocabulary written for the
Commission, the Federal Register and the WTO. The national agencies and
ministries added for Europe publish in their own languages and on a much
wider range of subjects, so this module adds three things:

  * COMMODITY — the bulk, widely traded farm commodities only, per language:
    grains (wheat, maize, barley, rice), oilseeds and vegetable oils
    (rapeseed, sunflower, soy, palm), sugar, dairy (milk, milk powder,
    butter), meat and livestock, coffee, cocoa, cotton, and fertiliser and
    biofuel as the input and the outlet.
  * MEASURE — the instruments that make an item a rule and not a story:
    tariff quotas, duties, licences, intervention, private storage,
    safeguards, export restrictions, blending mandates, the deforestation
    regulation, and the words for the legal act itself.
  * OUT_OF_SCOPE — what the monitor does not carry whatever else the title
    says: wine, spirits, beer, fruit and vegetables, olive oil, fish,
    tobacco, flowers, protected-origin foods, food safety, animal and plant
    health, rural development grants, promotion. A wine producers' agreement
    reached the monitor once; every adapter's title filter runs this list.

Two tests are offered. `in_scope` is for a stream that is already a rule
stream (an agency's notices to traders, a trade department's news): the title
must name a commodity or an instrument. `rule_in_scope` is for a general news
stream (a ministry, a paying agency's newsroom): the title and lead together
must name a commodity AND an instrument, because a ministry mentions wheat or
milk in visits, harvest reports and aid calendars every week.
"""
from __future__ import annotations

import re

from sources.agri_common import NOISE as NOISE_EN

_F = re.I | re.U


def _rx(*alternatives: str) -> re.Pattern:
    return re.compile(r"(?<!\w)(?:" + "|".join(alternatives) + r")(?!\w)", _F)


COMMODITY: dict[str, re.Pattern] = {
    "en": _rx(
        r"cereals?", r"grains?(?!-oriented)", r"wheat", r"maize", r"barley", r"rice", r"oilseeds?", r"rapeseed",
        r"sunflower\w*", r"soy\w*", r"palm oil", r"vegetable oils?", r"sugar", r"isoglucose",
        r"milk", r"dairy", r"butter", r"milk powder", r"beef", r"veal", r"cattle", r"pig ?meat",
        r"pork", r"poultry ?meat", r"sheep ?meat", r"lamb", r"livestock", r"meat", r"coffee",
        r"cocoa", r"cotton", r"fertili[sz]ers?", r"biofuels?", r"biodiesel", r"bioethanol",
        r"forest[- ]risk commodit\w+", r"agricultural (?:products?|commodit\w+|goods|imports?|exports?)",
        r"agri-?food (?:products?|imports?|exports?|trade)"),
    "fr": _rx(
        r"céréal\w+", r"blé", r"maïs", r"orge", r"riz", r"oléagineux", r"oléoprotéagineux", r"colza",
        r"tournesol", r"soja", r"huile de palme", r"huiles? végétales?", r"sucre", r"betteraves?",
        r"lait", r"laiti[eè]r\w*", r"beurre", r"viandes?", r"bovin\w*", r"porc\w*", r"volailles?",
        r"ovin\w*", r"bétail", r"café", r"cacao", r"coton", r"engrais", r"biocarburants?",
        r"grandes cultures", r"produits agricoles"),
    "de": _rx(
        r"getreide\w*", r"weizen\w*", r"mais", r"gerste", r"reis", r"ölsaaten", r"raps\w*",
        r"sonnenblumen\w*", r"soja\w*", r"palmöl\w*", r"pflanzenöl\w*", r"zucker\w*", r"milch\w*",
        r"butter", r"magermilchpulver", r"fleisch\w*", r"rind\w*", r"schweine\w*", r"geflügel\w*",
        r"vieh\w*", r"kaffee", r"kakao", r"baumwolle", r"dünge\w+", r"biokraftstoff\w*",
        r"agrarerzeugnis\w*", r"agrarprodukt\w*", r"agrarrohstoff\w*", r"ackerkultur\w*"),
    "es": _rx(
        r"cereal(?:es)?", r"trigo", r"maíz", r"cebada", r"arroz", r"oleaginosas?", r"colza",
        r"girasol", r"soja", r"aceite de palma", r"aceites? vegetal(?:es)?", r"azúcar", r"remolacha",
        r"leche", r"lácte\w+", r"mantequilla", r"carnes?", r"vacuno", r"porcino", r"avícola",
        r"ovino", r"ganad\w+", r"café", r"cacao", r"algodón", r"fertilizantes?", r"biocarburantes?",
        r"cultivos herbáceos", r"productos agr(?:ícolas|arios)"),
    "it": _rx(
        r"cereal[ei]", r"grano", r"frumento", r"mais", r"orzo", r"riso", r"semi oleosi",
        r"oleaginos\w+", r"colza", r"girasole", r"soia", r"olio di palma", r"zucchero",
        r"barbabietol\w+", r"latte", r"lattiero\w*", r"burro", r"carn[ei]", r"bovin\w+", r"suin\w+",
        r"avicol\w+", r"pollame", r"ovin\w+", r"zootecni\w+", r"bestiame", r"caffè", r"cacao",
        r"cotone", r"fertilizzanti", r"biocarburanti", r"seminativi", r"prodotti agricoli"),
    "nl": _rx(
        r"granen", r"graan\w*", r"tarwe", r"ma[iï]s", r"gerst", r"rijst", r"oliezaden", r"koolzaad",
        r"zonnebloem\w*", r"soja\w*", r"palmolie", r"plantaardige oliën", r"suiker\w*", r"melk\w*",
        r"zuivel\w*", r"boter", r"vlees\w*", r"rund\w+", r"varkens\w*", r"pluimvee\w*", r"veehouderij",
        r"koffie", r"cacao", r"katoen", r"kunstmest\w*", r"biobrandstof\w*", r"landbouwproducten",
        r"landbouwgoederen"),
    "pl": _rx(
        r"zboż\w+", r"zbóż", r"pszenic\w+", r"kukurydz\w+", r"jęczmie\w+", r"ryż\w*", r"oleist\w+",
        r"rzepak\w*", r"słonecznik\w*", r"soj[iaęą]", r"olej\w* palmow\w+", r"cuk(?:ier|r\w+)",
        r"burak\w+", r"mlek\w+", r"mleczn\w+", r"masł\w+", r"mięs\w+", r"wołowin\w+", r"wieprzowin\w+",
        r"dr(?:ób|obi\w+)", r"bydł\w+", r"trzod\w+", r"kaw[ayęą]", r"kakao", r"bawełn\w+",
        r"naw(?:óz|oz\w+)", r"biopaliw\w+", r"biokomponent\w+", r"produkt\w+ roln\w+",
        r"towar\w+ roln\w+"),
}

# Instruments named precisely enough that they need no commodity beside them
# only in an agriculture agency's own stream; in a ministry's they still do.
MEASURE: dict[str, re.Pattern] = {
    "en": _rx(
        r"tariff(?:-rate| rate)? (?:import )?quotas?", r"trqs?", r"import (?:dut(?:y|ies)|quotas?|licen[cs]\w*|tariffs?|bans?|restrictions?)",
        r"export (?:dut(?:y|ies)|quotas?|licen[cs]\w*|bans?|restrictions?|prohibitions?|refunds?)",
        r"minimum export prices?", r"notices? to traders", r"public intervention",
        r"intervention (?:buying|price|stocks?)", r"private storage", r"safeguards?",
        r"anti-dumping", r"countervailing", r"dut(?:y|ies)", r"tariffs?", r"quotas?", r"levy", r"levies",
        r"market (?:measures?|support|disturbance)", r"exceptional measures", r"crisis reserve",
        r"deforestation", r"eudr", r"due diligence", r"forest[- ]risk", r"blending (?:mandate|obligation)",
        r"renewable transport fuel", r"regulations?", r"legislation", r"statutory instrument", r"orders?",
        r"decrees?", r"resolutions?", r"rules?", r"consultations?", r"call for evidence", r"bans?",
        r"suspen\w+", r"prohibit\w+", r"embargo", r"autonomous trade measures", r"trade agreement",
        r"marketing standards?", r"contract(?:s|ual)? (?:rules|obligations|regulations)"),
    "fr": _rx(
        r"contingents? tarifaires?", r"droits? de douane", r"droits? à l[’']importation",
        r"certificats? d[’'](?:importation|exportation)", r"intervention publique", r"stockage privé",
        r"sauvegarde", r"restitutions?", r"arrêtés?", r"décrets?", r"ordonnances?", r"règlements?",
        r"projet de loi", r"loi", r"mesures? (?:de marché|exceptionnelles?|d[’']urgence|de crise)",
        r"déforestation", r"rdue", r"quotas?", r"taxes?", r"interdiction\w*", r"suspension", r"embargo",
        r"contractualisation", r"egalim", r"accord (?:commercial|de libre-échange)", r"mercosur",
        r"clauses? miroirs?", r"clause de sauvegarde", r"consultation publique"),
    "de": _rx(
        r"zollkontingent\w*", r"\w*kontingent\w*", r"einfuhrz[oö]ll\w*", r"z[oö]ll\w*", r"einfuhrlizenz\w*",
        r"ausfuhrlizenz\w*", r"lizenz\w*", r"intervention\w*", r"private[nr]? lagerhaltung",
        r"schutzklausel\w*", r"schutzmaßnahm\w*", r"\w*verordnung\w*", r"\w*gesetz\w*", r"entwaldung\w*",
        r"eudr", r"grenzschutz\w*", r"marktmaßnahm\w*", r"krisenmaßnahm\w*", r"krisenreserve",
        r"ausfuhr(?:verbot|beschränk)\w*", r"einfuhr(?:verbot|beschränk|regel)\w*", r"beimischung\w*",
        r"thg-quote", r"treibhausgasminderungsquote", r"nachhaltigkeitsverordnung\w*", r"richtpreis\w*",
        r"schwellenpreis\w*", r"freihandelsabkommen", r"mercosur", r"vernehmlassung\w*", r"bundesrat (?:beschliesst|verabschiedet|setzt|passt|senkt|erhöht|genehmigt)",
        r"lieferbeziehung\w*", r"artikel 148", r"marktorganisation\w*", r"sorgfaltspflicht\w*"),
    "es": _rx(
        r"contingentes? arancelari\w+", r"arancel\w*", r"certificados? de (?:importación|exportación)",
        r"intervención pública", r"almacenamiento privado", r"salvaguardia\w*", r"real decreto\w*",
        r"orden ministerial", r"reglamento\w*", r"anteproyecto\w*", r"proyecto de (?:ley|real decreto|orden)",
        r"ley", r"deforestación", r"medidas? (?:de mercado|excepcional(?:es)?|de crisis)",
        r"regulación de mercados", r"cadena alimentaria", r"consulta pública", r"audiencia pública",
        r"prohib\w+", r"suspen\w+", r"mercosur", r"contratos? (?:obligatorios?|lácteos?|alimentarios?)"),
    "it": _rx(
        r"contingent\w+ tariffar\w+", r"dazi\w*", r"titoli di (?:importazione|esportazione)",
        r"intervento pubblico", r"ammasso privato", r"salvaguardia", r"decret\w+", r"regolament\w+",
        r"disegno di legge", r"legge", r"deforestazione", r"misure (?:di mercato|eccezionali|di crisi)",
        r"pratiche sleali", r"divieto", r"sospension\w+", r"mercosur", r"registro telematico",
        r"granaio italia", r"circolare"),
    "nl": _rx(
        r"tariefcontingent\w*", r"contingent\w*", r"invoerrecht\w*", r"invoercertifica\w*",
        r"uitvoercertifica\w*", r"invoertarie\w+", r"interventie\w*", r"particuliere opslag",
        r"vrijwaring\w*", r"verordening\w*", r"regeling\w*", r"wetsvoorstel\w*", r"ontbossing\w*", r"eudr",
        r"marktmaatregel\w*", r"crisisreserve", r"invoerverbod\w*", r"uitvoerverbod\w*",
        r"bijmengverplichting\w*", r"handelsakkoord\w*", r"mercosur", r"internetconsultatie"),
    "pl": _rx(
        r"kontyngent\w*", r"c(?:ło|ła|łem|eł|łach)", r"celn\w+", r"pozwole\w+ na (?:przywóz|wywóz)",
        r"interwenc\w+", r"prywatn\w+ przechowywani\w+", r"zakaz\w* (?:importu|przywozu|wywozu|eksportu)",
        r"embargo", r"rozporządzeni\w+", r"ustaw\w+", r"projekt\w* (?:ustawy|rozporządzenia)",
        r"wylesiani\w+", r"eudr", r"import\w* z ukrainy", r"przywoz\w* z ukrainy", r"klauzul\w+ ochronn\w+",
        r"środk\w+ ochronn\w+", r"mercosur", r"umow\w+ (?:handlow\w+|kontraktacyjn\w+)",
        r"narodow\w+ cel\w* (?:wskaźnikow\w+|redukcyjn\w+)", r"rezerw\w+ kryzysow\w+",
        r"nadzwyczajn\w+ (?:środk\w+|pomoc\w*|wsparci\w+)"),
}

# Never carried, in any language. Checked against the TITLE only: a lead may
# mention a neighbouring product in passing.
OUT_OF_SCOPE = _rx(
    # wine, spirits, beer
    r"wines?", r"vins?", r"viticol\w*", r"vitivin\w*", r"vitícol\w*", r"viticultur\w*", r"vignobl\w*",
    r"vigne\w*", r"wein\w*", r"winzer\w*", r"vin[oi]", r"viñedo\w*", r"vigneti?", r"wijn\w*", r"win[oa]",
    r"winiarsk\w+", r"winorośl\w*", r"spirits?", r"spiritueux", r"spirituosen", r"alcoholic", r"whisk(?:e)?y",
    r"cognac", r"champagne", r"prosecco", r"beers?", r"bières?", r"bier\w*", r"cervezas?", r"birr[ae]",
    r"piw[oa]", r"hops?", r"houblon", r"hopfen", r"lúpulo", r"luppolo", r"cidre?", r"cider",
    # fruit and vegetables, potatoes, nuts, honey
    r"fruits?", r"vegetables?", r"légumes?", r"légumineuses?", r"obst\w*", r"gemüse\w*", r"frutas?",
    r"hortalizas?", r"hortofrut\w+", r"ortofrutt\w+", r"frutta", r"groenten?", r"owoc\w*", r"warzyw\w*",
    r"sadowni\w+", r"garlic", r"ail", r"knoblauch", r"ajos?", r"bananas?", r"bananes?", r"apples?",
    r"pommes?", r"citrus", r"agrumes?", r"cítricos?", r"agrumi", r"tomat\w+", r"potato(?:es)?",
    r"pommes de terre", r"kartoffel\w*", r"patatas?", r"patate", r"aardappel\w*", r"ziemniak\w*",
    r"mushrooms?", r"champignons?", r"nuts?", r"almonds?", r"almendras?", r"honey", r"miel", r"honig",
    r"miele", r"honing", r"mi[oó]d\w*", r"apicol\w+", r"apicultur\w+", r"pszczel\w+",
    # olive oil
    r"olive oil", r"olives?", r"huile d[’']olive", r"olivenöl", r"aceite de oliva", r"aceituna\w*",
    r"oliv[ao]r\w*", r"oleícol\w+", r"olivícol\w+", r"olio d[’']oliva", r"olio di oliva", r"olivicol\w+",
    r"olijfolie", r"oliw\w+",
    # fish
    r"fish\w*", r"seafood", r"aquaculture", r"pêche", r"poissons?", r"fisch\w*", r"aquakultur\w*",
    r"pesc[ah]\w*", r"pesquer\w+", r"acuicultura", r"acquacoltura", r"visserij\w*", r"\w*visserij",
    r"ryb\w+", r"ryback\w+", r"tuna", r"thon", r"salmon",
    # tobacco, flowers, textiles other than cotton, wool, silk, hemp
    r"tobacco", r"tabacs?", r"tabak\w*", r"tabaco", r"tabacco", r"tyto[nń]\w*", r"flowers?", r"fleurs?",
    r"horticult\w+", r"blumen\w*", r"zierpflanzen", r"flores", r"fiori", r"florovivais\w+", r"bloemen\w*",
    r"sierteelt", r"kwiat\w+",
    # protected origin and quality labels
    r"geographical indications?", r"protected (?:designation|food|geographical)\w*", r"pdo", r"pgi",
    r"indications? géographiques?", r"appellations?", r"aop", r"aoc", r"igp", r"label rouge",
    r"geschützte\w* (?:ursprungs|geografisch|geographisch)\w*", r"g\.u\.", r"g\.g\.a\.",
    r"denominaci(?:ón|ones) de origen", r"dop", r"denominazion\w+", r"chnp", r"chog",
    r"organic", r"biologique", r"agriculture bio", r"ökolandbau", r"öko-\w+", r"bio-\w+", r"ecológic\w+",
    r"biologic\w+", r"biologische", r"ekologiczn\w+",
    # food safety, animal and plant health and welfare
    r"food safety", r"food hygiene", r"sécurité sanitaire", r"lebensmittelsicherheit", r"seguridad alimentaria",
    r"sicurezza alimentare", r"voedselveiligheid", r"bezpieczeństw\w+ żywności", r"animal (?:health|welfare|diseases?)",
    r"plant health", r"santé (?:animale|végétale|des végétaux)", r"bien-être animal", r"tiergesundheit",
    r"tierschutz\w*", r"tierwohl\w*", r"tierseuch\w*", r"pflanzengesundheit", r"pflanzenschutz\w*",
    r"sanidad (?:animal|vegetal)", r"bienestar animal", r"sanità animale", r"benessere animale",
    r"fitosanitar\w+", r"phytosanitaire\w*", r"dierenwelzijn", r"dierziekt\w*", r"dobrostan\w*",
    r"weterynar\w+", r"veterinar\w+", r"vétérinaire\w*", r"veterinär\w*", r"bluetongue", r"blauzungen\w*",
    r"fièvre catarrhale", r"lengua azul", r"bird flu", r"avian", r"influenza", r"grippe aviaire",
    r"geflügelpest", r"vogelgrippe", r"gripe aviar", r"aviaria", r"vogelgriep", r"gryp\w+", r"swine fever",
    r"peste porcine", r"schweinepest", r"peste porcina", r"peste suina", r"varkenspest", r"asf",
    r"pomór\w*", r"foot[- ]and[- ]mouth", r"fièvre aphteuse", r"maul- und klauenseuche", r"fiebre aftosa",
    r"afta epizootica", r"pryszczyc\w+", r"dermatose\w*", r"dermatosis", r"lumpy skin", r"tubercul\w+",
    r"bovine tb", r"tb", r"antimicrobi\w+", r"antibioti\w+", r"pesticid\w+", r"residu\w+",
    r"salmonell\w+", r"novel foods?", r"labelling", r"étiquetage", r"kennzeichnung\w*", r"etiquetado",
    r"etichettatura", r"etikettering", r"znakowani\w+", r"wolves", r"wolf", r"loups?", r"lobos?", r"lupi",
    # rural development, promotion, education, social
    r"rural development", r"développement rural", r"ländliche\w* (?:entwicklung|räume?)",
    r"desarrollo rural", r"sviluppo rurale", r"plattelands\w*", r"rozwoj\w* obszarów wiejskich",
    r"leader", r"promotion\w*", r"promoción", r"promozione", r"promocj\w+", r"absatzförderung\w*",
    r"school (?:milk|fruit|scheme)", r"lait à l[’']école", r"schulmilch\w*", r"schulprogramm\w*",
    r"latte nelle scuole", r"leche escolar", r"schoolmelk", r"horses?", r"hippi\w+", r"chevaux", r"pferde\w*", r"caballos?", r"equin\w+",
    r"pets?", r"dogs?", r"cats?", r"chiens?", r"hunde\w*", r"bees?", r"abeilles?", r"bienen\w*",
    r"hunting", r"chasse", r"jagd\w*", r"caza", r"caccia", r"jacht",
    # by-products and niche crops the monitor does not follow
    r"hemp", r"chanvre", r"hanf", r"cáñamo", r"canapa", r"flax", r"lin", r"silk", r"wool", r"laine",
    r"seeds? (?:certification|marketing)", r"plant variet\w+", r"gmo", r"ogm", r"gentechni\w+",
    r"pet ?food", r"insects?", r"spices?", r"tea", r"thé", r"herbs?")

# Not a rule, in the languages agri_common.NOISE does not read.
NOISE_EU = _rx(
    # statistics, reports, forecasts, prices
    r"statisti\w+", r"estadística\w*", r"statystyk\w+", r"bilans?", r"conjoncture", r"note de conjoncture",
    r"\w*bericht\w*", r"marktlage", r"marktbeobachtung\w*", r"erntebericht\w*", r"ernteschätzung\w*",
    r"ernteprognos\w*", r"ernte 20\d\d", r"récolte\w*", r"prévisions?", r"cosecha\w*", r"previsi[oó]n\w*",
    r"raccolt[oa]", r"oogst\w*", r"zbior\w+", r"prognoz\w+", r"notowani\w+", r"harvest\w*", r"forecasts?",
    r"crop (?:report|estimate|monitoring)\w*", r"market (?:report|situation|monitor|update|prices?)\w*",
    r"prices? (?:rise|fall|drop|increase|decrease|up|down)", r"rapport\w*", r"informe\w*",
    r"rapport[oi]", r"raport\w*", r"studie\w*", r"étude\w*", r"estudio\w*", r"studi[oa]", r"analiz\w+",
    r"observatoire\w*", r"observatorio\w*", r"osservatorio", r"barom[eè]tre\w*", r"chiffres?", r"zahlen",
    r"cifras", r"cijfers", r"dane", r"wyniki", r"rekord\w*", r"récord", r"records?", r"reached", r"rose",
    r"exports? (?:reach|rise|exceed|grow|hit|up)\w*", r"eksport\w* (?:przekroczył|wzrósł|rośnie)\w*",
    r"exportaciones (?:crecen|aumentan|alcanzan|superan)\w*", r"milliards?", r"mrd", r"mld", r"millones",
    # visits, meetings, events, people
    r"besuch\w*", r"reise\w*", r"visite\w*", r"déplacement\w*", r"visita\w*", r"wizyt\w+", r"bezoek\w*",
    r"réunion\w*", r"rencontre\w*", r"treffen", r"gespräch\w*", r"reuni[oó]n\w*", r"incontr\w+",
    r"spotkani\w+", r"rozmow\w+", r"ontmoet\w+", r"overleg", r"konferen\w+", r"conférence\w*", r"colloque",
    r"salon\w*", r"messe\w*", r"grüne woche", r"feria\w*", r"fier[ae]", r"targ\w+", r"beurs", r"congr[eè]s",
    r"congreso", r"kongres\w*", r"jornada\w*", r"journée\w*", r"tagung\w*", r"webinar\w*", r"seminar\w*",
    r"séminaire\w*", r"szkoleni\w+", r"wettbewerb\w*", r"concours", r"concurso\w*", r"konkurs\w*",
    r"premio\w*", r"prix", r"preis(?:träger|verleihung)\w*", r"nagrod\w+", r"laureat\w*", r"lauréats?",
    r"gala", r"jubiläum\w*", r"anniversaire", r"aniversario", r"rocznic\w+", r"discours", r"rede",
    r"interview\w*", r"entrevista\w*", r"intervista", r"wywiad\w*", r"nomination\w*", r"ernennung\w*",
    r"nombramiento\w*", r"nomina", r"powołan\w+", r"mission to", r"delegation\w*", r"minister (?:meets|visits|welcomes|attends|speaks|opens)",
    # aid-scheme calendars, calls, payments
    r"appels? à (?:projets|candidatures|manifestation)\w*", r"aufruf\w*", r"bekanntmachung\w* (?:zur|der) förderung",
    r"förderaufruf\w*", r"förder\w+", r"convocatoria\w*", r"bando", r"bandi", r"avviso pubblico",
    r"nab[oó]r\w*", r"wniosk\w+", r"openstelling\w*", r"aanvragen", r"subsidie\w*", r"subvenci[oó]n\w*",
    r"subvention\w*", r"dotacj\w+", r"dopłat\w+", r"płatności", r"zaliczk\w+", r"paiements?", r"versement\w*",
    r"auszahlung\w*", r"pagos?", r"anticipos?", r"pagament[oi]", r"anticip[oi]", r"uitbetaling\w*",
    r"direktzahlung\w*", r"payments? (?:window|schedule|start|made|issued)", r"apply (?:now|for)",
    r"application (?:window|deadline|period)", r"how to apply", r"deadline (?:extended|approaching)",
    r"plazo\w*", r"termin\w* (?:składania|naboru)", r"antragsfrist\w*", r"importes unitarios",
    r"beneficiarios", r"bénéficiaires", r"indemni\w+", r"calamit\w+", r"sécheresse", r"sequía", r"siccità",
    r"dürre\w*", r"susz[aąy]", r"droogte", r"drought", r"floods?", r"inondations?", r"hochwasser",
    r"inundaciones", r"alluvion\w+", r"powod\w+", r"assicura\w+", r"seguros? agrarios?", r"assurance récolte",
    # corporate
    r"stellenangebot\w*", r"recrut\w+", r"empleo", r"rekrutacj\w+", r"vacature\w*", r"newsletter\w*",
    r"lettre d[’']information", r"boletín", r"biuletyn\w*", r"nieuwsbrief", r"broschüre\w*", r"brochure\w*",
    r"folleto\w*", r"podcast\w*", r"vidéo\w*", r"video\w*", r"infografi\w+", r"faq", r"website", r"site internet",
    r"portal\w*", r"app", r"digitalisierung", r"digitali[sz]a\w+", r"kontrol\w+ (?:planow|wynik)\w*",
    r"audit\w*", r"jahresbericht\w*", r"budget\w*", r"haushalt\w*", r"presupuesto\w*", r"budżet\w*", r"begroting")


# Instruments that exist only for farm commodities: naming one is enough, no
# commodity word is needed beside it.
SPECIFIC = _rx(
    r"public intervention", r"intervention (?:buying|stocks?)", r"private storage", r"deforestation",
    r"eudr", r"forest[- ]risk commodit\w+", r"agricultural safeguards?", r"common market organi[sz]ation",
    r"intervention publique", r"stockage privé", r"déforestation", r"organisation commune des marchés",
    r"öffentliche\w* intervention", r"private[nr]? lagerhaltung", r"entwaldung\w*", r"agrarmarktordnung\w*",
    r"intervención pública", r"almacenamiento privado", r"deforestación", r"intervento pubblico",
    r"ammasso privato", r"deforestazione", r"particuliere opslag", r"ontbossing\w*",
    r"prywatn\w+ przechowywani\w+", r"zakup\w* interwencyjn\w+", r"wylesiani\w+")


def excluded(title: str) -> bool:
    """A product or subject the monitor never carries, or an item that is
    never a rule (statistics, visits, aid calendars)."""
    return bool(OUT_OF_SCOPE.search(title) or NOISE_EU.search(title) or NOISE_EN.search(title))


def in_scope(title: str, lang: str = "en") -> bool:
    """For a stream that is already a rule stream (an agency's notices to
    traders): the title names an in-scope commodity or a farm-only
    instrument, and nothing excluded."""
    hit = COMMODITY[lang].search(title) or COMMODITY["en"].search(title) or SPECIFIC.search(title)
    return bool(hit) and not excluded(title)


def rule_in_scope(title: str, lead: str = "", lang: str = "en") -> bool:
    """For a general news stream: an in-scope commodity AND an instrument,
    read in the title and lead together (or a farm-only instrument in the
    title); exclusions are read in the title."""
    if excluded(title):
        return False
    if SPECIFIC.search(title):
        return True
    text = f"{title} {lead}"
    commodity = COMMODITY[lang].search(text) or COMMODITY["en"].search(text)
    measure = MEASURE[lang].search(text) or MEASURE["en"].search(text)
    return bool(commodity and measure)


# --------------------------------------------------------------------------
# GOV.UK reader, shared by the UK adapters (same interface as oil_ofsi.py:
# the documented search API for discovery, the content API for the text).
# --------------------------------------------------------------------------

GOVUK = "https://www.gov.uk"
GOVUK_SEARCH = f"{GOVUK}/api/search.json"
GOVUK_CONTENT = f"{GOVUK}/api/content"
_GOVUK_PDFS = 2


def govuk_rows(session, organisation: str, count: int = 150, **extra) -> list[dict]:
    """The organisation's most recently updated pages: title, link, date,
    format and one-line description. `extra` passes further search-API
    parameters (filter_format, reject_format: a value or a list)."""
    from core import UpstreamUnavailable, get_with_retry
    params = {"filter_organisations": organisation, "order": "-public_timestamp", "count": count,
              "fields": "title,link,public_timestamp,format,description", **extra}
    r = get_with_retry(session, GOVUK_SEARCH, timeout=45, params=params)
    try:
        rows = r.json().get("results") or []
    except ValueError as exc:
        raise UpstreamUnavailable(f"GOV.UK search API returned no JSON: {exc}")
    if not rows:
        raise UpstreamUnavailable(f"GOV.UK search API listed no pages for {organisation}")
    out = []
    for row in rows:
        title = " ".join((row.get("title") or "").split())
        link = row.get("link") or ""
        if not title or not link.startswith("/"):
            continue
        day = (row.get("public_timestamp") or "")[:10]
        out.append({"title": title, "link": link, "format": row.get("format") or "",
                    "description": " ".join((row.get("description") or "").split()),
                    "date": day if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day) else None})
    return out


def govuk_text(session, url: str, title: str, description: str = "") -> str:
    """Title, description, latest change note, body and the first PDFs of a
    GOV.UK page, from the content API."""
    from bs4 import BeautifulSoup
    from core import (CollectorError, extract_pdf_text, get_with_retry, html_to_text,
                      MAX_CONTENT_CHARS)
    path = url[len(GOVUK):]
    r = get_with_retry(session, f"{GOVUK_CONTENT}{path}", timeout=45)
    try:
        page = r.json()
    except ValueError as exc:
        raise CollectorError(f"GOV.UK content API returned invalid JSON for {path}: {exc}")
    details = page.get("details") or {}
    parts = [title, " ".join((page.get("description") or description or "").split())]
    history = sorted(details.get("change_history") or [],
                     key=lambda h: h.get("public_timestamp") or "", reverse=True)
    if history and history[0].get("note"):
        parts.append(f"Latest change ({(history[0].get('public_timestamp') or '')[:10]}): "
                     f"{' '.join(history[0]['note'].split())}")
    body = details.get("body")
    if isinstance(body, list):
        body = next((b.get("content") for b in body
                     if isinstance(b, dict) and b.get("content_type") == "text/html"), "")
    if body:
        parts.append(html_to_text(BeautifulSoup(body, "html.parser")))
    listed = [a for a in details.get("attachments") or [] if a.get("title")]
    if listed:
        parts.append("Documents on this page:\n" + "\n".join(
            f"- {' '.join(a['title'].split())}" for a in listed))
    read = 0
    for a in listed:
        link = a.get("url") or ""
        if read >= _GOVUK_PDFS or a.get("content_type") != "application/pdf" \
                or not link.startswith("https://assets.publishing.service.gov.uk/"):
            continue
        try:
            pdf = extract_pdf_text(get_with_retry(session, link, timeout=60).content)
        except Exception:      # a scanned or broken PDF leaves the page text standing
            continue
        read += 1
        if len(pdf) >= 200:
            parts.append(f"{' '.join(a['title'].split())}\n{pdf}")
    text = "\n\n".join(p for p in parts if p)
    if len(text) < 200:
        raise CollectorError(f"GOV.UK content API yielded too little text: {url}")
    return text[:MAX_CONTENT_CHARS]
