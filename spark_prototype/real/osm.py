"""OpenStreetMap level: what kind of place a shop is, from free public map data, no API key.

How it works:
1. For each city in OSM_CITIES (.env, default "Alto Adige") the list of every named shop,
   bar, restaurant, gym... is downloaded ONCE from the public Overpass server and saved in
   output/real/osm/. It is refreshed after 30 days.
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

from real.brands import ITALIAN_NAMES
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
    ("shop", "tobacco", "Tobacco and gambling", "Tobacconist"),
    ("shop", "e-cigarette", "Tobacco and gambling", "Tobacconist"),
    ("shop", "lottery", "Tobacco and gambling", "Betting and lotteries"),
    ("shop", "bookmaker", "Tobacco and gambling", "Betting and lotteries"),
    ("amenity", "casino", "Tobacco and gambling", "Betting and lotteries"),
    ("amenity", "gambling", "Tobacco and gambling", "Betting and lotteries"),
    ("amenity", "pharmacy", "Health and personal care", "Pharmacy"),
    ("healthcare", "pharmacy", "Health and personal care", "Pharmacy"),
    ("shop", "chemist", "Health and personal care", "Drugstore and cosmetics"),
    ("shop", "cosmetics", "Health and personal care", "Drugstore and cosmetics"),
    ("shop", "perfumery", "Health and personal care", "Drugstore and cosmetics"),
    ("shop", "hairdresser", "Health and personal care", "Barber and beauty"),
    ("shop", "beauty", "Health and personal care", "Barber and beauty"),
    ("shop", "nutrition_supplements", "Health and personal care", "Supplements"),
    ("shop", "optician", "Health and personal care", "Optician"),
    ("leisure", "fitness_centre", "Health and personal care", "Gym and sport"),
    ("leisure", "sports_centre", "Health and personal care", "Gym and sport"),
    ("leisure", "swimming_pool", "Health and personal care", "Gym and sport"),
    ("shop", "supermarket", "Groceries", "Supermarket"),
    ("shop", "convenience", "Groceries", "Grocery and corner shops"),
    ("shop", "greengrocer", "Groceries", "Grocery and corner shops"),
    ("shop", "deli", "Groceries", "Butcher and deli"),
    ("shop", "butcher", "Groceries", "Butcher and deli"),
    ("shop", "seafood", "Groceries", "Butcher and deli"),
    ("shop", "cheese", "Groceries", "Butcher and deli"),
    ("shop", "wine", "Groceries", "Butcher and deli"),
    ("shop", "alcohol", "Groceries", "Butcher and deli"),
    ("shop", "bakery", "Groceries", "Bakery and pastry"),
    ("shop", "pastry", "Groceries", "Bakery and pastry"),
    ("shop", "confectionery", "Groceries", "Bakery and pastry"),
    ("amenity", "marketplace", "Groceries", "Market"),
    ("amenity", "ice_cream", "Restaurants and bars", "Ice cream"),
    ("shop", "ice_cream", "Restaurants and bars", "Ice cream"),
    ("amenity", "cafe", "Restaurants and bars", "Bars and cafés"),
    ("amenity", "bar", "Restaurants and bars", "Pubs and cocktail bars"),
    ("amenity", "pub", "Restaurants and bars", "Pubs and cocktail bars"),
    ("amenity", "biergarten", "Restaurants and bars", "Pubs and cocktail bars"),
    ("amenity", "fast_food", "Restaurants and bars", "Fast food and street food"),
    ("amenity", "food_court", "Restaurants and bars", "Fast food and street food"),
    ("amenity", "restaurant", "Restaurants and bars", "Restaurants and pizzerias"),
    ("amenity", "nightclub", "Leisure and going out", "Clubs and nights out"),
    ("amenity", "cinema", "Leisure and going out", "Cinema, museums and shows"),
    ("amenity", "theatre", "Leisure and going out", "Cinema, museums and shows"),
    ("tourism", "museum", "Leisure and going out", "Cinema, museums and shows"),
    ("tourism", "gallery", "Leisure and going out", "Cinema, museums and shows"),
    ("tourism", "zoo", "Leisure and going out", "Cinema, museums and shows"),
    ("tourism", "aquarium", "Leisure and going out", "Cinema, museums and shows"),
    ("leisure", "bowling_alley", "Leisure and going out", "Cinema, museums and shows"),
    ("leisure", "escape_game", "Leisure and going out", "Cinema, museums and shows"),
    ("tourism", "hotel", "Leisure and going out", "Travel and accommodation"),
    ("tourism", "hostel", "Leisure and going out", "Travel and accommodation"),
    ("tourism", "guest_house", "Leisure and going out", "Travel and accommodation"),
    ("tourism", "apartment", "Leisure and going out", "Travel and accommodation"),
    ("tourism", "motel", "Leisure and going out", "Travel and accommodation"),
    ("tourism", "camp_site", "Leisure and going out", "Travel and accommodation"),
    ("shop", "video_games", "Leisure and going out", "Video games"),
    ("amenity", "fuel", "Transport", "Fuel"),
    ("amenity", "parking", "Transport", "Parking and tolls"),
    ("amenity", "taxi", "Transport", "Taxi and ride sharing"),
    ("amenity", "bicycle_rental", "Transport", "Bikes and scooters"),
    ("shop", "bicycle", "Transport", "Bikes and scooters"),
    ("shop", "clothes", "Shopping", "Clothes and shoes"),
    ("shop", "shoes", "Shopping", "Clothes and shoes"),
    ("shop", "fashion", "Shopping", "Clothes and shoes"),
    ("shop", "boutique", "Shopping", "Clothes and shoes"),
    ("shop", "bag", "Shopping", "Clothes and shoes"),
    ("shop", "jewelry", "Shopping", "Clothes and shoes"),
    ("shop", "sports", "Shopping", "Sports gear"),
    ("shop", "outdoor", "Shopping", "Sports gear"),
    ("shop", "books", "Shopping", "Books and newspapers"),
    ("shop", "newsagent", "Shopping", "Books and newspapers"),
    ("shop", "stationery", "Shopping", "Books and newspapers"),
    ("shop", "kiosk", "Shopping", "Books and newspapers"),
    ("shop", "electronics", "Shopping", "Electronics"),
    ("shop", "mobile_phone", "Shopping", "Electronics"),
    ("shop", "computer", "Shopping", "Electronics"),
    ("shop", "hardware", "Shopping", "Home and DIY"),
    ("shop", "doityourself", "Shopping", "Home and DIY"),
    ("shop", "furniture", "Shopping", "Home and DIY"),
    ("shop", "houseware", "Shopping", "Home and DIY"),
    ("shop", "kitchen", "Shopping", "Home and DIY"),
    ("shop", "garden_centre", "Shopping", "Home and DIY"),
    ("shop", "second_hand", "Shopping", "Second-hand"),
    ("shop", "charity", "Shopping", "Second-hand"),
    ("shop", "variety_store", "Shopping", "Other shops"),
    ("shop", "department_store", "Shopping", "Other shops"),
    ("shop", "gift", "Shopping", "Other shops"),
    ("amenity", "driving_school", "Other", "Driving school and car paperwork"),
    ("shop", "laundry", "Other", "Services"),
    ("shop", "dry_cleaning", "Other", "Services"),
    ("shop", "copyshop", "Other", "Services"),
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
            raise OSMError("OpenStreetMap: too many requests, try again in a few minutes.")
        raise OSMError(f"OpenStreetMap answered with error {e.code}.")
    except (urllib.error.URLError, TimeoutError) as e:
        raise OSMError(f"OpenStreetMap not reachable ({getattr(e, 'reason', e)}).")


def _area_id(city):
    q = urllib.parse.urlencode({"q": city, "format": "jsonv2", "limit": 5})
    res = _get(f"{NOMINATIM}?{q}", timeout=60)
    rels = [r for r in res if r.get("osm_type") == "relation"]
    if not rels:
        raise OSMError(f"City '{city}' not found on OpenStreetMap.")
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
        raise OSMError(f"no Overpass server answered for '{city}' ("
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
            main, sub = ITALIAN_NAMES.get(main, main), ITALIAN_NAMES.get(sub, sub)  # older caches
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
                log(f"OpenStreetMap {city}: skipped, {e}")
                failed.append(city)
                continue
            log(f"OpenStreetMap {city}: {len(got)} places" + (" (from cache)" if cached else
                                                                 " downloaded"))
            places += got
        if failed and len(failed) == len(cities):
            raise OSMError("no city downloaded. Try again later.")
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
