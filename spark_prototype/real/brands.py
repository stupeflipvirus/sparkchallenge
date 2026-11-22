"""Categories, brand dictionary and keyword rules for the real-data test.

Two levels: every movement gets a main category ("Benessere personale") and a
subcategory ("Palestra e sport").

- BRANDS: only well-known national or European chains and platforms, the kind a bank
  would already have. No local shops here.
- KEYWORDS: words that decide the category on their own, whoever the shop is
  ("TABACCHERIA ROSSI" is a tobacconist, "PIZZERIA DA MARIO" a restaurant). Italian,
  German and Spanish, since the statements come from Alto Adige and Erasmus trips.

Names are matched the way spark.normalize.merchant_name prints them: upper case, no
accents or punctuation ("Café Museion" -> "CAF MUSEION", "Pull&Bear" -> "PULL BEAR").
"""
import re

NO_SUB = "Non specificata"

# Main category -> subcategories, in display order.
TAXONOMY = {
    "Spesa alimentare": [
        "Supermercato", "Alimentari e minimarket", "Panetteria e pasticceria",
        "Macelleria e gastronomia", "Mercato",
    ],
    "Ristoranti e bar": [
        "Bar e caffè", "Ristorante e pizzeria", "Fast food e street food",
        "Consegne a domicilio", "Gelateria", "Pub e cocktail bar",
    ],
    "Svago e uscite": [
        "Discoteche e serate", "Biglietti ed eventi", "Cinema, musei e spettacoli",
        "Viaggi e alloggi", "Videogiochi",
    ],
    "Trasporti": [
        "Mezzi pubblici", "Treni e bus", "Voli", "Taxi e ride sharing", "Bici e monopattini",
        "Carburante", "Parcheggi e pedaggi",
    ],
    "Shopping": [
        "Abbigliamento e scarpe", "Online e marketplace", "Usato", "Elettronica",
        "Casa e fai da te", "Articoli sportivi", "Libri e giornali", "Altri negozi",
    ],
    "Benessere personale": [
        "Palestra e sport", "Drogheria e cosmesi", "Barbiere ed estetica",
        "Farmacia", "Integratori", "Ottica",
    ],
    "Tabacchi e giochi": ["Tabaccheria", "Scommesse e lotterie"],
    "Abbonamenti": [
        "Streaming video", "Musica", "Telefonia", "Cloud e software", "Canone e commissioni",
    ],
    "Casa e bollette": ["Affitto", "Bollette"],
    "Trasferimenti": ["Bonifici e ricariche"],
    "Risparmio e investimenti": ["Investimenti"],
    "Altro": ["Autoscuola e pratiche auto", "Servizi", "Wallet e intermediari"],
}
CATEGORIES = list(TAXONOMY)
BUDGET_CATEGORIES = ["Spesa alimentare", "Ristoranti e bar", "Svago e uscite", "Trasporti",
                     "Shopping", "Benessere personale", "Tabacchi e giochi", "Altro"]

# main -> sub -> chains
_BRANDS = {
    "Spesa alimentare": {
        "Supermercato": [
            "SPAR", "DESPAR", "EUROSPAR", "INTERSPAR", "LIDL", "ALDI", "MD", "ESSELUNGA", "CONAD",
            "COOP", "CARREFOUR", "EUROSPIN", "PENNY", "PAM", "POLI", "FAMILA", "MPREIS", "BILLA",
            "REWE", "EDEKA", "MERCADONA", "CONSUM", "TESCO", "AUCHAN", "BENNET", "NATURASI",
            "IPERCOOP", "TIGROS", "UNES", "IN S MERCATO", "TODIS",
        ],
        "Alimentari e minimarket": ["ELEVEN", "CARREFOUR EXPRESS"],
    },
    "Ristoranti e bar": {
        "Fast food e street food": [
            "MCDONALD", "BURGER KING", "KFC", "SUBWAY", "DOMINO", "FIVE GUYS", "POKE HOUSE",
            "TELEPIZZA", "SPIZZICO", "OLD WILD WEST", "ROADHOUSE",
        ],
        "Bar e caffè": ["STARBUCKS", "AUTOGRILL", "CHEF EXPRESS", "SSP"],
        "Ristorante e pizzeria": ["EATALY"],
        "Consegne a domicilio": [
            "DELIVEROO", "GLOVO", "FOODINHO", "JUST EAT", "UBER EATS", "WOLT", "FOODORA",
            "BOLT FOOD",
        ],
    },
    "Trasporti": {
        "Taxi e ride sharing": ["BOLT", "UBER", "FREENOW", "BLABLACAR"],
        "Bici e monopattini": ["LIME", "DOTT", "TIER"],
        "Treni e bus": [
            "FLIXBUS", "TRENITALIA", "ITALO", "TRENORD", "OEBB", "DB BAHN", "RENFE", "TRAINLINE",
            "AUTOGUIDOVIE",
        ],
        "Voli": ["RYANAIR", "EASYJET", "WIZZ AIR", "VUELING", "ITA AIRWAYS", "LUFTHANSA"],
        "Mezzi pubblici": [
            "AZIENDA TRASPORTI MILANESI", "ATV AZIENDA TRASPORTI VERONA", "EMT", "SASA",
        ],
        "Carburante": ["ENI", "ESSO", "SHELL", "TAMOIL", "ORLEN"],
        "Parcheggi e pedaggi": ["TELEPASS", "AUTOSTRADE"],
    },
    "Shopping": {
        "Abbigliamento e scarpe": [
            "ZARA", "PULL BEAR", "BERSHKA", "STRADIVARIUS", "PRIMARK", "OVS", "FOOT LOCKER",
            "JD SPORTS", "NIKE", "ADIDAS", "SUPREME", "PATTA", "SLAM JAM", "PVH",
            "TOMMY HILFIGER", "CALVIN KLEIN", "UNIQLO",
        ],
        "Online e marketplace": [
            "AMAZON", "AMZN", "TEMU", "SHEIN", "ZALANDO", "ALIEXPRESS", "EBAY", "SUPERBUY",
        ],
        "Usato": ["VINTED", "SUBITO"],
        "Elettronica": ["MEDIAWORLD", "MEDIA WORLD", "UNIEURO", "EURONICS", "APPLE STORE"],
        "Casa e fai da te": ["OBI", "IKEA", "LEROY MERLIN"],
        "Articoli sportivi": ["DECATHLON"],
        "Libri e giornali": ["WHSMITH", "FELTRINELLI", "MONDADORI"],
        "Altri negozi": ["AVOLTA"],
    },
    "Benessere personale": {
        "Drogheria e cosmesi": [
            "DM DROGERIE", "ROSSMANN", "TIGOTA", "ACQUA SAPONE", "DOUGLAS", "SEPHORA", "PRIMAPRIX",
        ],
        "Palestra e sport": ["FITACTIVE", "FIT ACTIVE", "MCFIT", "VIRGIN ACTIVE"],
        "Integratori": ["GYMBEAM", "PROZIS", "MYPROTEIN", "BULK"],
    },
    "Svago e uscite": {
        "Biglietti ed eventi": [
            "TICKETONE", "TICKETMASTER", "VIVATICKET", "FOURVENUES", "XCEED", "DICE",
        ],
        "Cinema, musei e spettacoli": [
            "CINEPLEXX", "UCI CINEMAS", "THE SPACE", "MADAME TUSSAUDS",
        ],
        "Videogiochi": ["STEAM", "PLAYSTATION", "NINTENDO", "INSTANT GAMING"],
        "Viaggi e alloggi": ["BOOKING", "AIRBNB", "HOSTELWORLD", "EXPEDIA"],
    },
    "Abbonamenti": {
        "Streaming video": ["NETFLIX", "DISNEY PLUS", "PRIME VIDEO", "AMAZON PRIME", "DAZN",
                            "NOW TV", "YOUTUBE"],
        "Musica": ["SPOTIFY", "APPLE MUSIC", "DEEZER"],
        "Cloud e software": ["APPLE COM BILL", "ICLOUD", "OPENAI", "CHATGPT", "GOOGLE ONE"],
        "Telefonia": ["ILIAD", "TIM", "VODAFONE", "WINDTRE", "FASTWEB", "HO MOBILE", "KENA"],
    },
    "Tabacchi e giochi": {
        "Tabaccheria": ["IQOS"],
        "Scommesse e lotterie": ["SISAL", "LOTTOMATICA", "SNAI", "BET", "EUROBET", "GOLDBET",
                                 "BETFLAG"],
    },
    "Altro": {
        "Autoscuola e pratiche auto": ["ACISERVICE", "ACI"],
        # payment apps used abroad: real spending, but the shop behind them is unknown
        "Wallet e intermediari": ["ALIPAY", "WECHAT PAY", "WECHATPAY", "WEIXIN PAY"],
    },
}

BRANDS = {b: (main, sub) for main, subs in _BRANDS.items()
          for sub, names in subs.items() for b in names}

# Keyword rules, checked in this order: the first match wins. The order matters where a
# name has two words: "BAR TABACCHI" is a tobacconist, "GELATERIA BAR" an ice-cream shop,
# "SUSHIBAR" a restaurant, "DISCO PUB" a club.
_KEYWORDS = [
    ("Tabacchi e giochi", "Tabaccheria",
     r"TABACCH\w*|TABAK\w*|TRAFIK|ESTANCO|TABACOS?|TOBACCO\w*|DOH ?A?NYBOLT|TRAFIKA"),
    ("Tabacchi e giochi", "Scommesse e lotterie",
     r"SCOMMESS\w*|BETTING|LOTTERIA|LOTTO|RICEVITORIA|CASINO|SALA GIOCHI"),
    ("Benessere personale", "Farmacia",
     r"FARMACIA|PARAFARMACIA|APOTHEKE|FARMACIE|PHARMA\w*"),
    ("Benessere personale", "Barbiere ed estetica",
     r"BARBER\w*|BARBIERE|PARRUCCH\w*|FRISEUR\w*|PELUQUER\w*|HAIR\w*|ESTETICA|BEAUTY|NAILS?"),
    ("Benessere personale", "Palestra e sport",
     r"PALESTRA|GYM\w*|FITNESS|CROSSFIT|PISCINA|SCHWIMMBAD|YOGA|PILATES|BOXE|"
     r"ASD|ASV|POLISPORTIVA|SPORTVEREIN|SPORTCLUB|CLUB DEPORTIVO|SPORTING CLUB"),
    ("Benessere personale", "Drogheria e cosmesi",
     r"DROGERIE|DROGHERIA|PROFUMERIA|PARFUMERIE|COSMETIC\w*|ERBORISTERIA"),
    ("Benessere personale", "Ottica", r"OTTICA|OPTIK\w*|OPTICA"),
    ("Spesa alimentare", "Panetteria e pasticceria",
     r"PANIFICIO|PANETTERIA|FORNO|PANADERIA|B(?:AE|A)CKEREI|PASTICCERIA|KONDITOREI|PASTELERIA"),
    ("Spesa alimentare", "Macelleria e gastronomia",
     r"MACELLERIA|METZGEREI|SALUMERIA|GASTRONOMIA|PESCHERIA|CARNICERIA|ENOTECA"),
    ("Spesa alimentare", "Supermercato",
     r"SUPERMERCAT\w*|SUPERMARKT|SUPERMARKET|SUPERMERCADO|IPERMERCATO|HIPERMERCADO"),
    ("Spesa alimentare", "Alimentari e minimarket",
     r"ALIMENTARI|MINIMARKET|MINI MARKET|MARKET|ULTRAMARINOS|LEBENSMITTEL|FRUTTA|VERDURA"),
    ("Spesa alimentare", "Mercato", r"MERCATO|MARKTHALLE|MERCAT"),
    ("Svago e uscite", "Discoteche e serate",
     r"DISCO\w*|NIGHT ?CLUB|BEACH CLUB|CLUBBING"),
    ("Ristoranti e bar", "Gelateria", r"GELAT\w*|EISDIELE|EISCAFE|HELADERIA"),
    ("Ristoranti e bar", "Consegne a domicilio", r"DELIVERY|LIEFER\w*"),
    ("Ristoranti e bar", "Fast food e street food",
     r"FAST FOOD|STREET FOOD|KEBAB\w*|\w*BURGER\w*|\w*GYROS|TACOS?|CHICKEN|POKE|PIADIN\w*|"
     r"TOAST|FRIGGITORIA|DONER|D NER|HOT DOG|FOOD TRUCK"),
    ("Ristoranti e bar", "Ristorante e pizzeria",
     r"RISTORANT\w*|RIST|RESTAURANT\w*|TRATTORIA|OSTERIA|PIZZ\w*|SUSHI\w*|BISTR\w*|GASTHAUS|"
     r"GASTHOF|TAVERNA|LOCANDA|BRASSERIE|RAMEN|WOK|STUBE|WIRTSHAUS|HUETTE|H TTE|TAPAS|TABERNA|"
     r"MENSA|CANTINA"),
    ("Ristoranti e bar", "Pub e cocktail bar",
     r"PUB|COCKTAIL\w*|LOUNGE|BIRRERIA|BREWERY|BRAUHAUS|WINE BAR|DRINK\w*|SPRITZ"),
    ("Ristoranti e bar", "Bar e caffè",
     r"\w*BAR|CAFF\w*|CAF|CAFE\w*|KAFFEE\w*|CAFETERIA|ESPRESSO|TEA ROOM"),
    ("Svago e uscite", "Viaggi e alloggi",
     r"HOTEL\w*|HOSTEL\w*|ALBERGO|RESIDENCE|APARTMENTS?|PENSION|GARNI|CAMPING|B B"),
    ("Svago e uscite", "Cinema, musei e spettacoli",
     r"CINEMA|KINO|CINE|TEATRO|THEATER|THEATRE|MUSEO|MUSEUM|MUSEION|ACQUARIO|AQUARIUM|"
     r"OCEANOGR\w*|ZOO|ESCAPE ROOM|BOWLING"),
    ("Svago e uscite", "Biglietti ed eventi", r"TICKET\w*|BIGLIETT\w*|EVENT\w*|CONCERT\w*"),
    ("Trasporti", "Parcheggi e pedaggi",
     r"PARCHEGG\w*|PARKING|PARKHAUS|GARAGE|PEDAGG\w*|AUTOSTRAD\w*|MAUT"),
    ("Trasporti", "Carburante",
     r"DISTRIBUTORE|CARBURANT\w*|BENZIN\w*|FUEL|TANKSTELLE|GASOLINERA"),
    ("Trasporti", "Taxi e ride sharing", r"TAXI|NCC"),
    ("Trasporti", "Mezzi pubblici", r"TRASPORTI|METRO|BUS|TRAM|SEILBAHN|FUNIVIA"),
    ("Trasporti", "Bici e monopattini", r"BICI|BIKE|SCOOTER|MONOPATTIN\w*"),
    ("Altro", "Autoscuola e pratiche auto", r"AUTOSCUOLA|FAHRSCHULE|AUTOESCUELA"),
    ("Altro", "Servizi", r"LAVANDERIA|WASCHSALON|TINTORIA|COPISTERIA|POSTE|CALZOLAIO"),
    ("Shopping", "Abbigliamento e scarpe",
     r"MODA|FASHION|BOUTIQUE|ABBIGLIAMENTO|SNEAK\w*|CALZATURE|SHOES?|SCHUH\w*|JEANS|OUTLET"),
    ("Shopping", "Libri e giornali",
     r"LIBRER\w*|BUCHHANDLUNG|EDICOLA|CARTOLERIA|PAPIERWAREN"),
    ("Shopping", "Articoli sportivi", r"SPORT\w*"),
    ("Shopping", "Casa e fai da te",
     r"FERRAMENTA|BRICO\w*|EISENWAREN|CASALINGHI|ARREDAMENT\w*|MOBILI|HOGAR"),
    ("Shopping", "Elettronica", r"ELETTRONIC\w*|ELEKTRO\w*|ELECTRONIC\w*|TELEFONIA"),
    ("Shopping", "Altri negozi", r"BAZAR|STORE|SHOP\w*|NEGOZIO|EMPORIO|TIENDA"),
]
KEYWORDS = [(re.compile(r"\b(?:" + rx + r")\b"), main, sub) for main, sub, rx in _KEYWORDS]


# MCC (merchant category code, 4 digits, set by the card networks) -> (main, sub).
# Only codes that say what the shop is. Generic ones are left out on purpose and the
# cascade goes on: 5999 misc retail, 7299 misc services, 7999 recreation, 5311 department
# stores, 6012/6051 financial, 4829 money transfer, 5399 general merchandise.
MCC = {
    "5411": ("Spesa alimentare", "Supermercato"),
    "5422": ("Spesa alimentare", "Macelleria e gastronomia"),
    "5441": ("Spesa alimentare", "Panetteria e pasticceria"),
    "5451": ("Spesa alimentare", "Macelleria e gastronomia"),
    "5462": ("Spesa alimentare", "Panetteria e pasticceria"),
    "5499": ("Spesa alimentare", "Alimentari e minimarket"),
    "5921": ("Spesa alimentare", "Macelleria e gastronomia"),
    "5812": ("Ristoranti e bar", "Ristorante e pizzeria"),
    "5811": ("Ristoranti e bar", "Ristorante e pizzeria"),
    "5814": ("Ristoranti e bar", "Fast food e street food"),
    "5813": ("Ristoranti e bar", "Pub e cocktail bar"),
    "5993": ("Tabacchi e giochi", "Tabaccheria"),
    "7995": ("Tabacchi e giochi", "Scommesse e lotterie"),
    "7800": ("Tabacchi e giochi", "Scommesse e lotterie"),
    "7801": ("Tabacchi e giochi", "Scommesse e lotterie"),
    "7802": ("Tabacchi e giochi", "Scommesse e lotterie"),
    "5912": ("Benessere personale", "Farmacia"),
    "5122": ("Benessere personale", "Farmacia"),
    "5977": ("Benessere personale", "Drogheria e cosmesi"),
    "7230": ("Benessere personale", "Barbiere ed estetica"),
    "7298": ("Benessere personale", "Barbiere ed estetica"),
    "7997": ("Benessere personale", "Palestra e sport"),
    "7941": ("Benessere personale", "Palestra e sport"),
    "8043": ("Benessere personale", "Ottica"),
    "4111": ("Trasporti", "Mezzi pubblici"),
    "4131": ("Trasporti", "Treni e bus"),
    "4112": ("Trasporti", "Treni e bus"),
    "4121": ("Trasporti", "Taxi e ride sharing"),
    "4511": ("Trasporti", "Voli"),
    "3000": ("Trasporti", "Voli"),
    "5541": ("Trasporti", "Carburante"),
    "5542": ("Trasporti", "Carburante"),
    "5983": ("Trasporti", "Carburante"),
    "7523": ("Trasporti", "Parcheggi e pedaggi"),
    "4784": ("Trasporti", "Parcheggi e pedaggi"),
    "7512": ("Trasporti", "Taxi e ride sharing"),
    "5651": ("Shopping", "Abbigliamento e scarpe"),
    "5691": ("Shopping", "Abbigliamento e scarpe"),
    "5699": ("Shopping", "Abbigliamento e scarpe"),
    "5621": ("Shopping", "Abbigliamento e scarpe"),
    "5611": ("Shopping", "Abbigliamento e scarpe"),
    "5661": ("Shopping", "Abbigliamento e scarpe"),
    "5944": ("Shopping", "Abbigliamento e scarpe"),
    "5732": ("Shopping", "Elettronica"),
    "5734": ("Shopping", "Elettronica"),
    "5045": ("Shopping", "Elettronica"),
    "4812": ("Shopping", "Elettronica"),
    "5251": ("Shopping", "Casa e fai da te"),
    "5200": ("Shopping", "Casa e fai da te"),
    "5712": ("Shopping", "Casa e fai da te"),
    "5719": ("Shopping", "Casa e fai da te"),
    "5941": ("Shopping", "Articoli sportivi"),
    "5942": ("Shopping", "Libri e giornali"),
    "5994": ("Shopping", "Libri e giornali"),
    "5943": ("Shopping", "Libri e giornali"),
    "5931": ("Shopping", "Usato"),
    "5964": ("Shopping", "Online e marketplace"),
    "7832": ("Svago e uscite", "Cinema, musei e spettacoli"),
    "7922": ("Svago e uscite", "Biglietti ed eventi"),
    "7991": ("Svago e uscite", "Cinema, musei e spettacoli"),
    "7933": ("Svago e uscite", "Cinema, musei e spettacoli"),
    "7011": ("Svago e uscite", "Viaggi e alloggi"),
    "4722": ("Svago e uscite", "Viaggi e alloggi"),
    "7994": ("Svago e uscite", "Videogiochi"),
    "5816": ("Svago e uscite", "Videogiochi"),
    "4814": ("Abbonamenti", "Telefonia"),
    "4899": ("Abbonamenti", "Streaming video"),
    "5815": ("Abbonamenti", "Streaming video"),
    "5817": ("Abbonamenti", "Cloud e software"),
    "5818": ("Abbonamenti", "Cloud e software"),
    "4900": ("Casa e bollette", "Bollette"),
    "8299": ("Altro", "Servizi"),
    "7210": ("Altro", "Servizi"),
    "7211": ("Altro", "Servizi"),
    "7216": ("Altro", "Servizi"),
}
# Codes the table can't settle alone: the same code covers places of different kinds.
# They go to the LLM together with the name ("DISCO PUB X" + 5813 is a club, "BAR X" + 5813
# a bar); the table answer is used only if the LLM can't tell or there is no LLM.
MCC_ASK_LLM = {"5813"}

# What a code means, in words: sent to the LLM next to the number, so the model does not
# need to know the MCC list by heart (a test showed it did not know 5993).
MCC_DESC = {
    "5411": "grocery stores, supermarkets", "5422": "meat and seafood markets",
    "5441": "candy and confectionery stores", "5451": "dairy products stores",
    "5462": "bakeries", "5499": "miscellaneous food stores, convenience stores",
    "5921": "liquor stores", "5811": "caterers", "5812": "restaurants",
    "5813": "bars, pubs, nightclubs (drinking places)", "5814": "fast food restaurants",
    "5993": "cigar stores, tobacconists", "7995": "betting, lotteries, gambling",
    "7800": "government lotteries", "7801": "online gambling", "7802": "horse racing betting",
    "5912": "pharmacies", "5122": "drugs and pharmaceuticals", "5977": "cosmetic stores",
    "7230": "barber and beauty shops", "7298": "health and beauty spas",
    "7997": "clubs, gyms, sports clubs", "7941": "sports clubs and promoters",
    "8043": "opticians", "4111": "local commuter transport", "4131": "bus lines",
    "4112": "passenger railways", "4121": "taxis and limousines", "4511": "airlines",
    "5541": "service stations", "5542": "automated fuel dispensers", "5983": "fuel dealers",
    "7523": "parking lots and garages", "4784": "tolls and bridge fees", "7512": "car rental",
    "5651": "family clothing stores", "5691": "men's and women's clothing stores",
    "5699": "apparel and accessory shops", "5621": "women's ready-to-wear stores",
    "5611": "men's clothing stores", "5661": "shoe stores", "5944": "jewelry stores",
    "5732": "electronics stores", "5734": "computer software stores",
    "5045": "computers and peripherals", "4812": "telephone equipment",
    "5251": "hardware stores", "5200": "home supply warehouse stores",
    "5712": "furniture stores", "5719": "home furnishing specialty stores",
    "5941": "sporting goods stores", "5942": "book stores", "5994": "news dealers",
    "5943": "stationery stores", "5931": "used merchandise stores",
    "5964": "direct marketing catalog merchants", "7832": "cinemas",
    "7922": "theatrical producers, ticket agencies", "7991": "tourist attractions",
    "7933": "bowling alleys", "7011": "hotels and lodging", "4722": "travel agencies",
    "7994": "video game arcades", "5816": "digital goods: games",
    "4814": "telecommunication services", "4899": "cable and streaming services",
    "5815": "digital goods: media", "5817": "digital goods: applications",
    "5818": "digital goods: large merchants", "4900": "utilities",
    "8299": "schools and educational services", "7210": "laundry services",
    "7211": "laundries", "7216": "dry cleaners",
    # generic codes: not in the MCC table, still useful as a hint
    "5999": "miscellaneous retail stores", "7299": "miscellaneous personal services",
    "7999": "recreation services, not elsewhere classified", "5311": "department stores",
    "5399": "general merchandise", "6012": "financial institutions",
    "4829": "money transfer", "6051": "quasi-cash, crypto", "5331": "variety stores",
    "5310": "discount stores", "8999": "professional services",
}


def mcc_text(code):
    """'5993' -> '5993 (cigar stores, tobacconists)' for the LLM."""
    if not code:
        return ""
    desc = MCC_DESC.get(code) or ("airline" if "3000" <= code <= "3299" else
                                  "hotel or lodging" if "3501" <= code <= "3999" else "")
    return f"{code} ({desc})" if desc else code


for _code in range(3000, 3300):              # airline-specific codes
    MCC.setdefault(str(_code), ("Trasporti", "Voli"))
for _code in range(3501, 4000):              # hotel-chain-specific codes
    MCC.setdefault(str(_code), ("Svago e uscite", "Viaggi e alloggi"))


def keyword(name):
    """First keyword rule that matches the shop name: (main, sub, word) or Nones."""
    for rx, main, sub in KEYWORDS:
        m = rx.search(name)
        if m:
            return main, sub, m.group(0)
    return None, None, None


def find_category(text, contains=False):
    """Case-insensitive lookup of a main category name; None if it is not one.
    With contains=True also free text that mentions it ("Barbiere / Benessere Personale")."""
    t = text.strip().lower()
    exact = next((c for c in CATEGORIES if c.lower() == t), None)
    if exact or not contains:
        return exact
    return next((c for c in CATEGORIES if c.lower() in t), None)


def parse_answer(text):
    """'Benessere personale > Palestra e sport' or just 'Benessere personale'."""
    if not text:
        return None, None
    main, _, sub = str(text).partition(">")
    main = find_category(main)
    if not main:
        return None, None
    sub = sub.strip()
    sub = next((s for s in TAXONOMY[main] if s.lower() == sub.lower()), NO_SUB) if sub else NO_SUB
    return main, sub
