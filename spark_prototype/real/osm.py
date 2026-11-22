"""OpenStreetMap level: what kind of place a shop is, from free public map data, no API key.

How it works:
1. For each city in OSM_CITIES (.env, default "Alto Adige") the list of every named shop,
   bar, restaurant, gym... is downloaded ONCE from the public Overpass server and saved in
   output/reale/osm/. It is refreshed after 30 days.
2. Shop names from the statement are matched against that list ON THIS COMPUTER.
   Only the city name is sent to OpenStreetMap, never the names of the shops you visit.

Fair use of the free servers: one Nominatim request per city (to find its boundary), one
Overpass request per city, a descriptive User-Agent, results cached.
"""
import json
import re
import ssl
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from spark.normalize import CITIES, merchant_name

NOMINATIM = "https://nominatim.openstreetmap.org/search"
OVERPASS = [                               # public servers, tried in order when one is busy
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]
USER_AGENT = "SparkMoneyPrototype/1.0 (university prototype; shop categorization)"
MAX_AGE_DAYS = 30

# OSM tag -> (main category, subcategory). Checked in this order: the first tag found wins.
TAGS = [
    ("shop", "tobacco", "Tabacchi e giochi", "Tabaccheria"),
    ("shop", "e-cigarette", "Tabacchi e giochi", "Tabaccheria"),
    ("shop", "lottery", "Tabacchi e giochi", "Scommesse e lotterie"),
    ("shop", "bookmaker", "Tabacchi e giochi", "Scommesse e lotterie"),
    ("amenity", "casino", "Tabacchi e giochi", "Scommesse e lotterie"),
    ("amenity", "gambling", "Tabacchi e giochi", "Scommesse e lotterie"),
    ("amenity", "pharmacy", "Benessere personale", "Farmacia"),
    ("healthcare", "pharmacy", "Benessere personale", "Farmacia"),
    ("shop", "chemist", "Benessere personale", "Drogheria e cosmesi"),
    ("shop", "cosmetics", "Benessere personale", "Drogheria e cosmesi"),
    ("shop", "perfumery", "Benessere personale", "Drogheria e cosmesi"),
    ("shop", "hairdresser", "Benessere personale", "Barbiere ed estetica"),
    ("shop", "beauty", "Benessere personale", "Barbiere ed estetica"),
    ("shop", "nutrition_supplements", "Benessere personale", "Integratori"),
    ("shop", "optician", "Benessere personale", "Ottica"),
    ("leisure", "fitness_centre", "Benessere personale", "Palestra e sport"),
    ("leisure", "sports_centre", "Benessere personale", "Palestra e sport"),
    ("leisure", "swimming_pool", "Benessere personale", "Palestra e sport"),
    ("shop", "supermarket", "Spesa alimentare", "Supermercato"),
    ("shop", "convenience", "Spesa alimentare", "Alimentari e minimarket"),
    ("shop", "greengrocer", "Spesa alimentare", "Alimentari e minimarket"),
    ("shop", "deli", "Spesa alimentare", "Macelleria e gastronomia"),
    ("shop", "butcher", "Spesa alimentare", "Macelleria e gastronomia"),
    ("shop", "seafood", "Spesa alimentare", "Macelleria e gastronomia"),
    ("shop", "cheese", "Spesa alimentare", "Macelleria e gastronomia"),
    ("shop", "wine", "Spesa alimentare", "Macelleria e gastronomia"),
    ("shop", "alcohol", "Spesa alimentare", "Macelleria e gastronomia"),
    ("shop", "bakery", "Spesa alimentare", "Panetteria e pasticceria"),
    ("shop", "pastry", "Spesa alimentare", "Panetteria e pasticceria"),
    ("shop", "confectionery", "Spesa alimentare", "Panetteria e pasticceria"),
    ("amenity", "marketplace", "Spesa alimentare", "Mercato"),
    ("amenity", "ice_cream", "Ristoranti e bar", "Gelateria"),
    ("shop", "ice_cream", "Ristoranti e bar", "Gelateria"),
    ("amenity", "cafe", "Ristoranti e bar", "Bar e caffè"),
    ("amenity", "bar", "Ristoranti e bar", "Pub e cocktail bar"),
    ("amenity", "pub", "Ristoranti e bar", "Pub e cocktail bar"),
    ("amenity", "biergarten", "Ristoranti e bar", "Pub e cocktail bar"),
    ("amenity", "fast_food", "Ristoranti e bar", "Fast food e street food"),
    ("amenity", "food_court", "Ristoranti e bar", "Fast food e street food"),
    ("amenity", "restaurant", "Ristoranti e bar", "Ristorante e pizzeria"),
    ("amenity", "nightclub", "Svago e uscite", "Discoteche e serate"),
    ("amenity", "cinema", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("amenity", "theatre", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("tourism", "museum", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("tourism", "gallery", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("tourism", "zoo", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("tourism", "aquarium", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("leisure", "bowling_alley", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("leisure", "escape_game", "Svago e uscite", "Cinema, musei e spettacoli"),
    ("tourism", "hotel", "Svago e uscite", "Viaggi e alloggi"),
    ("tourism", "hostel", "Svago e uscite", "Viaggi e alloggi"),
    ("tourism", "guest_house", "Svago e uscite", "Viaggi e alloggi"),
    ("tourism", "apartment", "Svago e uscite", "Viaggi e alloggi"),
    ("tourism", "motel", "Svago e uscite", "Viaggi e alloggi"),
    ("tourism", "camp_site", "Svago e uscite", "Viaggi e alloggi"),
    ("shop", "video_games", "Svago e uscite", "Videogiochi"),
    ("amenity", "fuel", "Trasporti", "Carburante"),
    ("amenity", "parking", "Trasporti", "Parcheggi e pedaggi"),
    ("amenity", "taxi", "Trasporti", "Taxi e ride sharing"),
    ("amenity", "bicycle_rental", "Trasporti", "Bici e monopattini"),
    ("shop", "bicycle", "Trasporti", "Bici e monopattini"),
    ("shop", "clothes", "Shopping", "Abbigliamento e scarpe"),
    ("shop", "shoes", "Shopping", "Abbigliamento e scarpe"),
    ("shop", "fashion", "Shopping", "Abbigliamento e scarpe"),
    ("shop", "boutique", "Shopping", "Abbigliamento e scarpe"),
    ("shop", "bag", "Shopping", "Abbigliamento e scarpe"),
    ("shop", "jewelry", "Shopping", "Abbigliamento e scarpe"),
    ("shop", "sports", "Shopping", "Articoli sportivi"),
    ("shop", "outdoor", "Shopping", "Articoli sportivi"),
    ("shop", "books", "Shopping", "Libri e giornali"),
    ("shop", "newsagent", "Shopping", "Libri e giornali"),
    ("shop", "stationery", "Shopping", "Libri e giornali"),
    ("shop", "kiosk", "Shopping", "Libri e giornali"),
    ("shop", "electronics", "Shopping", "Elettronica"),
    ("shop", "mobile_phone", "Shopping", "Elettronica"),
    ("shop", "computer", "Shopping", "Elettronica"),
    ("shop", "hardware", "Shopping", "Casa e fai da te"),
    ("shop", "doityourself", "Shopping", "Casa e fai da te"),
    ("shop", "furniture", "Shopping", "Casa e fai da te"),
    ("shop", "houseware", "Shopping", "Casa e fai da te"),
    ("shop", "kitchen", "Shopping", "Casa e fai da te"),
    ("shop", "garden_centre", "Shopping", "Casa e fai da te"),
    ("shop", "second_hand", "Shopping", "Usato"),
    ("shop", "charity", "Shopping", "Usato"),
    ("shop", "variety_store", "Shopping", "Altri negozi"),
    ("shop", "department_store", "Shopping", "Altri negozi"),
    ("shop", "gift", "Shopping", "Altri negozi"),
    ("amenity", "driving_school", "Altro", "Autoscuola e pratiche auto"),
    ("shop", "laundry", "Altro", "Servizi"),
    ("shop", "dry_cleaning", "Altro", "Servizi"),
    ("shop", "copyshop", "Altro", "Servizi"),
]


class OSMError(RuntimeError):
    pass


def fold(text):
    """'Gasthaus Müller' -> 'Gasthaus Muller', so umlauts don't break the match."""
    text = text.replace("ß", "ss").replace("ẞ", "SS")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def norm(name):
    """Shop name as printed on the statement, cleaned like the rest of the cascade."""
    return merchant_name(fold(name))


def norm_place(name):
    """Name on the map: same cleaning but city words are kept ("Vecchia Milano" stays whole)."""
    s = re.sub(r"[^A-Z ]", " ", fold(name).upper())
    s = re.sub(r"\b[A-Z]\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def category(tags):
    for key, value, main, sub in TAGS:
        if tags.get(key) == value:
            return main, sub
    return None


def _get(url, data=None, timeout=180):
    import certifi                       # python.org builds on macOS have no system CA bundle
    ctx = ssl.create_default_context(cafile=certifi.where())
    req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise OSMError("OpenStreetMap: troppe richieste, riprova tra qualche minuto.")
        raise OSMError(f"OpenStreetMap ha risposto con errore {e.code}.")
    except (urllib.error.URLError, TimeoutError) as e:
        raise OSMError(f"OpenStreetMap non raggiungibile ({getattr(e, 'reason', e)}).")


def _area_id(city):
    q = urllib.parse.urlencode({"q": city, "format": "jsonv2", "limit": 5})
    res = _get(f"{NOMINATIM}?{q}", timeout=60)
    rels = [r for r in res if r.get("osm_type") == "relation"]
    if not rels:
        raise OSMError(f"Città '{city}' non trovata su OpenStreetMap.")
    places = ("city", "town", "village", "municipality")
    best = next((r for r in rels if r.get("addresstype") in places), rels[0])
    return 3600000000 + int(best["osm_id"]), best["display_name"]


def download(city, folder):
    """Named places of one city, from the cache when fresh. -> (places, from_cache)."""
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", fold(city).lower()).strip("_")
    path = folder / f"{slug}.json"
    if path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        if time.time() - cached.get("downloaded", 0) < MAX_AGE_DAYS * 86400:
            return cached["places"], True
    area, label = _area_id(city)
    query = (f'[out:json][timeout:170];area({area})->.a;'
             f'nwr["name"][~"^(shop|amenity|leisure|tourism|healthcare)$"~"."](area.a);out tags;')
    body = urllib.parse.urlencode({"data": query}).encode()
    data, errors = None, []
    for server in OVERPASS:
        try:
            data = _get(server, body)
            break
        except OSMError as e:
            errors.append(f"{urllib.parse.urlparse(server).netloc}: {e}")
            time.sleep(2)
    if data is None:
        raise OSMError(f"nessun server Overpass ha risposto per '{city}' ("
                       + "; ".join(errors) + ")")
    places = []
    for el in data.get("elements", []):
        tags = el.get("tags", {})
        cat = category(tags)
        if cat:
            places.append([tags["name"], cat[0], cat[1]])
    path.write_text(json.dumps({"city": city, "area": label, "downloaded": time.time(),
                                "places": places}, ensure_ascii=False), encoding="utf-8")
    return places, False


class OSMIndex:
    """Local lookup: shop name from the statement -> category of the matching OSM place."""

    def __init__(self, places):
        self.exact = {}
        for name, main, sub in places:
            n = norm_place(name)
            if len(n.replace(" ", "")) >= 4 and n not in CITIES:
                self.exact.setdefault(n.replace(" ", ""), {}).setdefault((main, sub), name)
        self.keys = list(self.exact)

    @classmethod
    def for_cities(cls, cities, folder, log=print):
        places, failed = [], []
        for city in cities:
            try:
                got, cached = download(city, folder)
            except OSMError as e:           # one city down must not stop the others
                log(f"OpenStreetMap {city}: saltata, {e}")
                failed.append(city)
                continue
            log(f"OpenStreetMap {city}: {len(got)} locali" + (" (dalla cache)" if cached else
                                                                 " scaricati"))
            places += got
        if failed and len(failed) == len(cities):
            raise OSMError("nessuna città scaricata. Riprova più tardi.")
        return cls(places)

    def _agree(self, keys):
        found = {}
        for k in keys:
            for cat, name in self.exact[k].items():
                found.setdefault(cat, name)
        if len(found) == 1:                 # only when every candidate says the same thing
            (main, sub), name = next(iter(found.items()))
            return main, sub, name
        return None

    def lookup(self, description):
        n = norm(description)
        if n in CITIES:                                   # "Bolzano" alone says nothing
            return None
        n = n.replace(" ", "")
        if len(n) < 4:
            return None
        if n in self.exact:                               # same name
            return self._agree([n])
        if len(n) >= 6:
            # "Weinstube" -> "Weinstubenhaus", or "Da Gino Mch" -> "Da Gino" (only a short store
            # code left over: "Bar Roma Centrale" must not become "Bar Roma")
            pre = [k for k in self.keys if k.startswith(n)
                   or (len(k) >= 6 and n.startswith(k) and len(n) - len(k) <= 4)]
            if pre:
                return self._agree(pre)
        # No fuzzy matching: "ROSSIS" is not "ROSSI", "VECCHIA PISA" is not "VECCHIA ROMA".
        return None
