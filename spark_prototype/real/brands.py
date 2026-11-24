"""Categories, brand dictionary and keyword rules for the real-data test.

Two levels: every movement gets a main category ("Health and personal care") and a
subcategory ("Gym and sport").

- BRANDS: only well-known national or European chains and platforms, the kind a bank
  would already have. No local shops here.
- KEYWORDS: words that decide the category on their own, whoever the shop is
  ("TABACCHERIA ROSSI" is a tobacconist, "PIZZERIA DA MARIO" a restaurant). Italian,
  German and Spanish, since the statements come from Alto Adige and Erasmus trips.

Names are matched the way spark.normalize.merchant_name prints them: upper case, no
accents or punctuation ("Café Roma" -> "CAF ROMA", "Pull&Bear" -> "PULL BEAR").
"""
import re

NO_SUB = "Unspecified"

# Main category -> subcategories, in display order.
TAXONOMY = {
    "Groceries": [
        "Supermarket", "Grocery and corner shops", "Bakery and pastry",
        "Butcher and deli", "Market",
    ],
    "Restaurants and bars": [
        "Bars and cafés", "Restaurants and pizzerias", "Fast food and street food",
        "Food delivery", "Ice cream", "Pubs and cocktail bars",
    ],
    "Leisure and going out": [
        "Clubs and nights out", "Tickets and events", "Cinema, museums and shows",
        "Travel and accommodation", "Video games",
    ],
    "Transport": [
        "Public transport", "Trains and coaches", "Flights", "Taxi and ride sharing", "Bikes and scooters",
        "Fuel", "Parking and tolls",
    ],
    "Shopping": [
        "Clothes and shoes", "Online and marketplaces", "Second-hand", "Electronics",
        "Home and DIY", "Sports gear", "Books and newspapers", "Other shops",
    ],
    "Health and personal care": [
        "Gym and sport", "Drugstore and cosmetics", "Barber and beauty",
        "Pharmacy", "Supplements", "Optician",
    ],
    "Tobacco and gambling": ["Tobacconist", "Betting and lotteries"],
    "Subscriptions": [
        "Video streaming", "Music", "Phone", "Cloud and software", "Account fees",
    ],
    "Home and bills": ["Rent", "Utility bills"],
    "Transfers": ["Transfers and top-ups"],
    "Savings and investments": ["Investments"],
    "Other": ["Driving school and car paperwork", "Services", "Wallets and intermediaries"],
}
CATEGORIES = list(TAXONOMY)
BUDGET_CATEGORIES = ["Groceries", "Restaurants and bars", "Leisure and going out", "Transport",
                     "Shopping", "Health and personal care", "Tobacco and gambling", "Other"]

# main -> sub -> chains
_BRANDS = {
    "Groceries": {
        "Supermarket": [
            "SPAR", "DESPAR", "EUROSPAR", "INTERSPAR", "LIDL", "ALDI", "MD", "ESSELUNGA", "CONAD",
            "COOP", "CARREFOUR", "EUROSPIN", "PENNY", "PAM", "POLI", "FAMILA", "MPREIS", "BILLA",
            "REWE", "EDEKA", "MERCADONA", "CONSUM", "TESCO", "AUCHAN", "BENNET", "NATURASI",
            "IPERCOOP", "TIGROS", "UNES", "IN S MERCATO", "TODIS",
        ],
        "Grocery and corner shops": ["ELEVEN", "CARREFOUR EXPRESS"],
    },
    "Restaurants and bars": {
        "Fast food and street food": [
            "MCDONALD", "BURGER KING", "KFC", "SUBWAY", "DOMINO", "FIVE GUYS", "POKE HOUSE",
            "TELEPIZZA", "SPIZZICO", "OLD WILD WEST", "ROADHOUSE",
        ],
        "Bars and cafés": ["STARBUCKS", "AUTOGRILL", "CHEF EXPRESS", "SSP"],
        "Restaurants and pizzerias": ["EATALY"],
        "Food delivery": [
            "DELIVEROO", "GLOVO", "FOODINHO", "JUST EAT", "UBER EATS", "WOLT", "FOODORA",
            "BOLT FOOD",
        ],
    },
    "Transport": {
        "Taxi and ride sharing": ["BOLT", "UBER", "FREENOW", "BLABLACAR"],
        "Bikes and scooters": ["LIME", "DOTT", "TIER"],
        "Trains and coaches": [
            "FLIXBUS", "TRENITALIA", "ITALO", "TRENORD", "OEBB", "DB BAHN", "RENFE", "TRAINLINE",
            "AUTOGUIDOVIE",
        ],
        "Flights": ["RYANAIR", "EASYJET", "WIZZ AIR", "VUELING", "ITA AIRWAYS", "LUFTHANSA"],
        "Public transport": [
            "AZIENDA TRASPORTI MILANESI", "ATV AZIENDA TRASPORTI VERONA", "EMT", "SASA",
        ],
        "Fuel": ["ENI", "ESSO", "SHELL", "TAMOIL", "ORLEN"],
        "Parking and tolls": ["TELEPASS", "AUTOSTRADE"],
    },
    "Shopping": {
        "Clothes and shoes": [
            "ZARA", "PULL BEAR", "BERSHKA", "STRADIVARIUS", "PRIMARK", "OVS", "FOOT LOCKER",
            "JD SPORTS", "NIKE", "ADIDAS", "SUPREME", "PATTA", "SLAM JAM", "PVH",
            "TOMMY HILFIGER", "CALVIN KLEIN", "UNIQLO",
        ],
        "Online and marketplaces": [
            "AMAZON", "AMZN", "TEMU", "SHEIN", "ZALANDO", "ALIEXPRESS", "EBAY", "SUPERBUY",
        ],
        "Second-hand": ["VINTED", "SUBITO"],
        "Electronics": ["MEDIAWORLD", "MEDIA WORLD", "UNIEURO", "EURONICS", "APPLE STORE"],
        "Home and DIY": ["OBI", "IKEA", "LEROY MERLIN"],
        "Sports gear": ["DECATHLON"],
        "Books and newspapers": ["WHSMITH", "FELTRINELLI", "MONDADORI"],
        "Other shops": ["AVOLTA"],
    },
    "Health and personal care": {
        "Drugstore and cosmetics": [
            "DM DROGERIE", "ROSSMANN", "TIGOTA", "ACQUA SAPONE", "DOUGLAS", "SEPHORA", "PRIMAPRIX",
        ],
        "Gym and sport": ["FITACTIVE", "FIT ACTIVE", "MCFIT", "VIRGIN ACTIVE"],
        "Supplements": ["GYMBEAM", "PROZIS", "MYPROTEIN", "BULK"],
    },
    "Leisure and going out": {
        "Tickets and events": [
            "TICKETONE", "TICKETMASTER", "VIVATICKET", "FOURVENUES", "XCEED", "DICE",
        ],
        "Cinema, museums and shows": [
            "CINEPLEXX", "UCI CINEMAS", "THE SPACE", "MADAME TUSSAUDS",
        ],
        "Video games": ["STEAM", "PLAYSTATION", "NINTENDO", "INSTANT GAMING"],
        "Travel and accommodation": ["BOOKING", "AIRBNB", "HOSTELWORLD", "EXPEDIA"],
    },
    "Subscriptions": {
        "Video streaming": ["NETFLIX", "DISNEY PLUS", "PRIME VIDEO", "AMAZON PRIME", "DAZN",
                            "NOW TV", "YOUTUBE"],
        "Music": ["SPOTIFY", "APPLE MUSIC", "DEEZER"],
        "Cloud and software": ["APPLE COM BILL", "ICLOUD", "OPENAI", "CHATGPT", "GOOGLE ONE"],
        "Phone": ["ILIAD", "TIM", "VODAFONE", "WINDTRE", "FASTWEB", "HO MOBILE", "KENA"],
    },
    "Tobacco and gambling": {
        "Tobacconist": ["IQOS"],
        "Betting and lotteries": ["SISAL", "LOTTOMATICA", "SNAI", "BET", "EUROBET", "GOLDBET",
                                 "BETFLAG"],
    },
    "Other": {
        "Driving school and car paperwork": ["ACISERVICE", "ACI"],
        # payment apps used abroad: real spending, but the shop behind them is unknown
        "Wallets and intermediaries": ["ALIPAY", "WECHAT PAY", "WECHATPAY", "WEIXIN PAY"],
    },
}

BRANDS = {b: (main, sub) for main, subs in _BRANDS.items()
          for sub, names in subs.items() for b in names}

# Keyword rules, checked in this order: the first match wins. The order matters where a
# name has two words: "BAR TABACCHI" is a tobacconist, "GELATERIA BAR" an ice-cream shop,
# "SUSHIBAR" a restaurant, "DISCO PUB" a club.
_KEYWORDS = [
    ("Tobacco and gambling", "Tobacconist",
     r"TABACCH\w*|TABAK\w*|TRAFIK|ESTANCO|TABACOS?|TOBACCO\w*|DOH ?A?NYBOLT|TRAFIKA"),
    ("Tobacco and gambling", "Betting and lotteries",
     r"SCOMMESS\w*|BETTING|LOTTERIA|LOTTO|RICEVITORIA|CASINO|SALA GIOCHI"),
    ("Health and personal care", "Pharmacy",
     r"FARMACIA|PARAFARMACIA|APOTHEKE|FARMACIE|PHARMA\w*"),
    ("Health and personal care", "Barber and beauty",
     r"BARBER\w*|BARBIERE|PARRUCCH\w*|FRISEUR\w*|PELUQUER\w*|HAIR\w*|ESTETICA|BEAUTY|NAILS?"),
    ("Health and personal care", "Gym and sport",
     r"PALESTRA|GYM\w*|FITNESS|CROSSFIT|PISCINA|SCHWIMMBAD|YOGA|PILATES|BOXE|"
     r"ASD|ASV|POLISPORTIVA|SPORTVEREIN|SPORTCLUB|CLUB DEPORTIVO|SPORTING CLUB"),
    ("Health and personal care", "Drugstore and cosmetics",
     r"DROGERIE|DROGHERIA|PROFUMERIA|PARFUMERIE|COSMETIC\w*|ERBORISTERIA"),
    ("Health and personal care", "Optician", r"OTTICA|OPTIK\w*|OPTICA"),
    ("Groceries", "Bakery and pastry",
     r"PANIFICIO|PANETTERIA|FORNO|PANADERIA|B(?:AE|A)CKEREI|PASTICCERIA|KONDITOREI|PASTELERIA"),
    ("Groceries", "Butcher and deli",
     r"MACELLERIA|METZGEREI|SALUMERIA|GASTRONOMIA|PESCHERIA|CARNICERIA|ENOTECA"),
    ("Groceries", "Supermarket",
     r"SUPERMERCAT\w*|SUPERMARKT|SUPERMARKET|SUPERMERCADO|IPERMERCATO|HIPERMERCADO"),
    ("Groceries", "Grocery and corner shops",
     r"ALIMENTARI|MINIMARKET|MINI MARKET|MARKET|ULTRAMARINOS|LEBENSMITTEL|FRUTTA|VERDURA"),
    ("Groceries", "Market", r"MERCATO|MARKTHALLE|MERCAT"),
    ("Leisure and going out", "Clubs and nights out",
     r"DISCO\w*|NIGHT ?CLUB|BEACH CLUB|CLUBBING"),
    ("Restaurants and bars", "Ice cream", r"GELAT\w*|EISDIELE|EISCAFE|HELADERIA"),
    ("Restaurants and bars", "Food delivery", r"DELIVERY|LIEFER\w*"),
    ("Restaurants and bars", "Fast food and street food",
     r"FAST FOOD|STREET FOOD|KEBAB\w*|\w*BURGER\w*|\w*GYROS|TACOS?|CHICKEN|POKE|PIADIN\w*|"
     r"TOAST|FRIGGITORIA|DONER|D NER|HOT DOG|FOOD TRUCK"),
    ("Restaurants and bars", "Restaurants and pizzerias",
     r"RISTORANT\w*|RIST|RESTAURANT\w*|TRATTORIA|OSTERIA|PIZZ\w*|SUSHI\w*|BISTR\w*|GASTHAUS|"
     r"GASTHOF|TAVERNA|LOCANDA|BRASSERIE|RAMEN|WOK|STUBE|WIRTSHAUS|HUETTE|H TTE|TAPAS|TABERNA|"
     r"MENSA|CANTINA"),
    ("Restaurants and bars", "Pubs and cocktail bars",
     r"PUB|COCKTAIL\w*|LOUNGE|BIRRERIA|BREWERY|BRAUHAUS|WINE BAR|DRINK\w*|SPRITZ"),
    ("Restaurants and bars", "Bars and cafés",
     r"\w*BAR|CAFF\w*|CAF|CAFE\w*|KAFFEE\w*|CAFETERIA|ESPRESSO|TEA ROOM"),
    ("Leisure and going out", "Travel and accommodation",
     r"HOTEL\w*|HOSTEL\w*|ALBERGO|RESIDENCE|APARTMENTS?|PENSION|GARNI|CAMPING|B B"),
    ("Leisure and going out", "Cinema, museums and shows",
     r"CINEMA|KINO|CINE|TEATRO|THEATER|THEATRE|MUSEO|MUSEUM|MUSEION|ACQUARIO|AQUARIUM|"
     r"OCEANOGR\w*|ZOO|ESCAPE ROOM|BOWLING"),
    ("Leisure and going out", "Tickets and events", r"TICKET\w*|BIGLIETT\w*|EVENT\w*|CONCERT\w*"),
    ("Transport", "Parking and tolls",
     r"PARCHEGG\w*|PARKING|PARKHAUS|GARAGE|PEDAGG\w*|AUTOSTRAD\w*|MAUT"),
    ("Transport", "Fuel",
     r"DISTRIBUTORE|CARBURANT\w*|BENZIN\w*|FUEL|TANKSTELLE|GASOLINERA"),
    ("Transport", "Taxi and ride sharing", r"TAXI|NCC"),
    ("Transport", "Public transport", r"TRASPORTI|METRO|BUS|TRAM|SEILBAHN|FUNIVIA"),
    ("Transport", "Bikes and scooters", r"BICI|BIKE|SCOOTER|MONOPATTIN\w*"),
    ("Other", "Driving school and car paperwork", r"AUTOSCUOLA|FAHRSCHULE|AUTOESCUELA"),
    ("Other", "Services", r"LAVANDERIA|WASCHSALON|TINTORIA|COPISTERIA|POSTE|CALZOLAIO"),
    ("Shopping", "Clothes and shoes",
     r"MODA|FASHION|BOUTIQUE|ABBIGLIAMENTO|SNEAK\w*|CALZATURE|SHOES?|SCHUH\w*|JEANS|OUTLET"),
    ("Shopping", "Books and newspapers",
     r"LIBRER\w*|BUCHHANDLUNG|EDICOLA|CARTOLERIA|PAPIERWAREN"),
    ("Shopping", "Sports gear", r"SPORT\w*"),
    ("Shopping", "Home and DIY",
     r"FERRAMENTA|BRICO\w*|EISENWAREN|CASALINGHI|ARREDAMENT\w*|MOBILI|HOGAR"),
    ("Shopping", "Electronics", r"ELETTRONIC\w*|ELEKTRO\w*|ELECTRONIC\w*|TELEFONIA"),
    ("Shopping", "Other shops", r"BAZAR|STORE|SHOP\w*|NEGOZIO|EMPORIO|TIENDA"),
]
KEYWORDS = [(re.compile(r"\b(?:" + rx + r")\b"), main, sub) for main, sub, rx in _KEYWORDS]


# MCC (merchant category code, 4 digits, set by the card networks) -> (main, sub).
# Only codes that say what the shop is. Generic ones are left out on purpose and the
# cascade goes on: 5999 misc retail, 7299 misc services, 7999 recreation, 5311 department
# stores, 6012/6051 financial, 4829 money transfer, 5399 general merchandise.
MCC = {
    "5411": ("Groceries", "Supermarket"),
    "5422": ("Groceries", "Butcher and deli"),
    "5441": ("Groceries", "Bakery and pastry"),
    "5451": ("Groceries", "Butcher and deli"),
    "5462": ("Groceries", "Bakery and pastry"),
    "5499": ("Groceries", "Grocery and corner shops"),
    "5921": ("Groceries", "Butcher and deli"),
    "5812": ("Restaurants and bars", "Restaurants and pizzerias"),
    "5811": ("Restaurants and bars", "Restaurants and pizzerias"),
    "5814": ("Restaurants and bars", "Fast food and street food"),
    "5813": ("Restaurants and bars", "Pubs and cocktail bars"),
    "5993": ("Tobacco and gambling", "Tobacconist"),
    "7995": ("Tobacco and gambling", "Betting and lotteries"),
    "7800": ("Tobacco and gambling", "Betting and lotteries"),
    "7801": ("Tobacco and gambling", "Betting and lotteries"),
    "7802": ("Tobacco and gambling", "Betting and lotteries"),
    "5912": ("Health and personal care", "Pharmacy"),
    "5122": ("Health and personal care", "Pharmacy"),
    "5977": ("Health and personal care", "Drugstore and cosmetics"),
    "7230": ("Health and personal care", "Barber and beauty"),
    "7298": ("Health and personal care", "Barber and beauty"),
    "7997": ("Health and personal care", "Gym and sport"),
    "7941": ("Health and personal care", "Gym and sport"),
    "8043": ("Health and personal care", "Optician"),
    "4111": ("Transport", "Public transport"),
    "4131": ("Transport", "Trains and coaches"),
    "4112": ("Transport", "Trains and coaches"),
    "4121": ("Transport", "Taxi and ride sharing"),
    "4511": ("Transport", "Flights"),
    "3000": ("Transport", "Flights"),
    "5541": ("Transport", "Fuel"),
    "5542": ("Transport", "Fuel"),
    "5983": ("Transport", "Fuel"),
    "7523": ("Transport", "Parking and tolls"),
    "4784": ("Transport", "Parking and tolls"),
    "7512": ("Transport", "Taxi and ride sharing"),
    "5651": ("Shopping", "Clothes and shoes"),
    "5691": ("Shopping", "Clothes and shoes"),
    "5699": ("Shopping", "Clothes and shoes"),
    "5621": ("Shopping", "Clothes and shoes"),
    "5611": ("Shopping", "Clothes and shoes"),
    "5661": ("Shopping", "Clothes and shoes"),
    "5944": ("Shopping", "Clothes and shoes"),
    "5732": ("Shopping", "Electronics"),
    "5734": ("Shopping", "Electronics"),
    "5045": ("Shopping", "Electronics"),
    "4812": ("Shopping", "Electronics"),
    "5251": ("Shopping", "Home and DIY"),
    "5200": ("Shopping", "Home and DIY"),
    "5712": ("Shopping", "Home and DIY"),
    "5719": ("Shopping", "Home and DIY"),
    "5941": ("Shopping", "Sports gear"),
    "5942": ("Shopping", "Books and newspapers"),
    "5994": ("Shopping", "Books and newspapers"),
    "5943": ("Shopping", "Books and newspapers"),
    "5931": ("Shopping", "Second-hand"),
    "5964": ("Shopping", "Online and marketplaces"),
    "7832": ("Leisure and going out", "Cinema, museums and shows"),
    "7922": ("Leisure and going out", "Tickets and events"),
    "7991": ("Leisure and going out", "Cinema, museums and shows"),
    "7933": ("Leisure and going out", "Cinema, museums and shows"),
    "7011": ("Leisure and going out", "Travel and accommodation"),
    "4722": ("Leisure and going out", "Travel and accommodation"),
    "7994": ("Leisure and going out", "Video games"),
    "5816": ("Leisure and going out", "Video games"),
    "4814": ("Subscriptions", "Phone"),
    "4899": ("Subscriptions", "Video streaming"),
    "5815": ("Subscriptions", "Video streaming"),
    "5817": ("Subscriptions", "Cloud and software"),
    "5818": ("Subscriptions", "Cloud and software"),
    "4900": ("Home and bills", "Utility bills"),
    "8299": ("Other", "Services"),
    "7210": ("Other", "Services"),
    "7211": ("Other", "Services"),
    "7216": ("Other", "Services"),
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
    MCC.setdefault(str(_code), ("Transport", "Flights"))
for _code in range(3501, 4000):              # hotel-chain-specific codes
    MCC.setdefault(str(_code), ("Leisure and going out", "Travel and accommodation"))


def keyword(name):
    """First keyword rule that matches the shop name: (main, sub, word) or Nones."""
    for rx, main, sub in KEYWORDS:
        m = rx.search(name)
        if m:
            return main, sub, m.group(0)
    return None, None, None


ITALIAN_NAMES = {  # older files (LLM cache, labels, corrections) used the Italian names
    "Spesa alimentare": "Groceries",
    "Supermercato": "Supermarket",
    "Alimentari e minimarket": "Grocery and corner shops",
    "Panetteria e pasticceria": "Bakery and pastry",
    "Macelleria e gastronomia": "Butcher and deli",
    "Mercato": "Market",
    "Ristoranti e bar": "Restaurants and bars",
    "Bar e caffè": "Bars and cafés",
    "Ristorante e pizzeria": "Restaurants and pizzerias",
    "Fast food e street food": "Fast food and street food",
    "Consegne a domicilio": "Food delivery",
    "Gelateria": "Ice cream",
    "Pub e cocktail bar": "Pubs and cocktail bars",
    "Svago e uscite": "Leisure and going out",
    "Discoteche e serate": "Clubs and nights out",
    "Biglietti ed eventi": "Tickets and events",
    "Cinema, musei e spettacoli": "Cinema, museums and shows",
    "Viaggi e alloggi": "Travel and accommodation",
    "Videogiochi": "Video games",
    "Trasporti": "Transport",
    "Mezzi pubblici": "Public transport",
    "Treni e bus": "Trains and coaches",
    "Voli": "Flights",
    "Taxi e ride sharing": "Taxi and ride sharing",
    "Bici e monopattini": "Bikes and scooters",
    "Carburante": "Fuel",
    "Parcheggi e pedaggi": "Parking and tolls",
    "Abbigliamento e scarpe": "Clothes and shoes",
    "Online e marketplace": "Online and marketplaces",
    "Usato": "Second-hand",
    "Elettronica": "Electronics",
    "Casa e fai da te": "Home and DIY",
    "Articoli sportivi": "Sports gear",
    "Libri e giornali": "Books and newspapers",
    "Altri negozi": "Other shops",
    "Benessere personale": "Health and personal care",
    "Palestra e sport": "Gym and sport",
    "Drogheria e cosmesi": "Drugstore and cosmetics",
    "Barbiere ed estetica": "Barber and beauty",
    "Farmacia": "Pharmacy",
    "Integratori": "Supplements",
    "Ottica": "Optician",
    "Tabacchi e giochi": "Tobacco and gambling",
    "Tabaccheria": "Tobacconist",
    "Scommesse e lotterie": "Betting and lotteries",
    "Abbonamenti": "Subscriptions",
    "Streaming video": "Video streaming",
    "Musica": "Music",
    "Telefonia": "Phone",
    "Cloud e software": "Cloud and software",
    "Canone e commissioni": "Account fees",
    "Casa e bollette": "Home and bills",
    "Affitto": "Rent",
    "Bollette": "Utility bills",
    "Trasferimenti": "Transfers",
    "Bonifici e ricariche": "Transfers and top-ups",
    "Risparmio e investimenti": "Savings and investments",
    "Investimenti": "Investments",
    "Altro": "Other",
    "Autoscuola e pratiche auto": "Driving school and car paperwork",
    "Servizi": "Services",
    "Wallet e intermediari": "Wallets and intermediaries",
    "Entrate": "Income",
    "Da verificare": "To review",
    "Non specificata": "Unspecified",
}
_ALIAS = {k.lower(): v for k, v in ITALIAN_NAMES.items()}


def find_category(text, contains=False):
    """Case-insensitive lookup of a main category name (English, or the old Italian one);
    None if it is not one. With contains=True also free text that mentions it
    ("Barber / Health and personal care")."""
    t = text.strip().lower()
    exact = next((c for c in CATEGORIES if c.lower() == t), None)
    if not exact and _ALIAS.get(t) in CATEGORIES:
        exact = _ALIAS[t]
    if exact or not contains:
        return exact
    return (next((c for c in CATEGORIES if c.lower() in t), None)
            or next((v for k, v in _ALIAS.items() if v in CATEGORIES and k in t), None))


def parse_answer(text):
    """'Benessere personale > Palestra e sport' or just 'Benessere personale'."""
    if not text:
        return None, None
    main, _, sub = str(text).partition(">")
    main = find_category(main)
    if not main:
        return None, None
    sub = sub.strip()
    sub = _ALIAS.get(sub.lower(), sub)
    sub = next((s for s in TAXONOMY[main] if s.lower() == sub.lower()), NO_SUB) if sub else NO_SUB
    return main, sub
