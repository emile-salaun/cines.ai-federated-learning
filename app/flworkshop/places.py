"""Where a SuperNode says it is, for the room map: a city or a country, declared by the
participant, never guessed from the network.

    from flworkshop import places
    places.resolve("Clermont-Ferrand")    # -> ("clermont-ferrand-fr", "Clermont-Ferrand, France", "")
    places.resolve("lyonn")               # closest match, with a note
    places.resolve("Brest, France")       # a country after a comma picks between namesakes
    places.lookup("lyon-fr")              # name, country, lat, lon

The list (places_data.py, generated from GeoNames, CC BY 4.0, and Natural Earth) holds,
in Europe, every town of 15,000 inhabitants and more plus a few research sites, and
every country: a smaller place is declared as the nearest town or as its country. Only
the place id (`lyon-fr`) leaves the participant's machine.
"""

import difflib
import re
import unicodedata
from functools import lru_cache

from flworkshop.places_data import CITIES, COUNTRIES

PREFERRED_COUNTRY = "fr"   # between namesakes (Brest, France / Belarus), the French city


def norm(text: str) -> str:
    """Lower case, no accents, no punctuation, St/Ste written out."""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return " ".join("saint" if w == "st" else "sainte" if w == "ste" else w for w in words)


@lru_cache(maxsize=1)
def _index() -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """alias -> place ids, for cities (largest first) and for countries."""
    cities: dict[str, list[str]] = {}
    for pid, (*_, aliases) in CITIES.items():
        for alias in aliases:
            cities.setdefault(alias, []).append(pid)
    countries: dict[str, list[str]] = {}
    for pid, (*_, aliases) in COUNTRIES.items():
        for alias in aliases:
            countries.setdefault(alias, []).append(pid)
    return cities, countries


def lookup(place_id: str) -> dict | None:
    """Name, country and coordinates of a place id, or None if unknown."""
    row = CITIES.get(place_id) or COUNTRIES.get(place_id)
    if row is None:
        return None
    name, country, lat, lon, _ = row
    return {"name": name, "country": country, "lat": lat, "lon": lon,
            "kind": "city" if place_id in CITIES else "country"}


def label(place_id: str) -> str:
    info = lookup(place_id)
    if info is None:
        return place_id
    return info["name"] if info["kind"] == "country" else f"{info['name']}, {info['country']}"


def _country_of(pid: str) -> str:
    return pid.rsplit("-", 1)[-1]


def _pick(ids: list[str], country: str | None) -> tuple[str | None, list[str]]:
    """Among namesakes: the given country, else the preferred one, else the largest."""
    if country:
        ids = [i for i in ids if _country_of(i) == country]
        return (ids[0] if ids else None), []
    chosen = next((i for i in ids if _country_of(i) == PREFERRED_COUNTRY), ids[0])
    return chosen, [i for i in ids if i != chosen]


def resolve(text: str) -> tuple[str, str, str]:
    """Free text -> (place id, label, note). Raises ValueError if nothing is close."""
    if lookup(str(text).strip()) is not None:              # already an id
        pid = str(text).strip()
        return pid, label(pid), ""
    city_part, _, country_part = str(text).partition(",")
    key, cities, countries = norm(city_part), *_index()
    country = None
    if country_part.strip():
        found = countries.get(norm(country_part))
        if not found:
            raise ValueError(f"Unknown country {country_part.strip()!r}.")
        country = found[0]
    if not key:
        raise ValueError("Empty place: give a city or a country, e.g. city='Lyon'.")

    if key in cities:
        pid, others = _pick(cities[key], country)
        if pid:
            note = ("Also: " + "; ".join(label(o) for o in others)
                    + f". Write city='{city_part.strip()}, <country>' for another one."
                    if others else "")
            return pid, label(pid), note
    if key in countries and not country:
        pid = countries[key][0]
        return pid, label(pid), ""

    close = difflib.get_close_matches(key, list(cities) + list(countries), n=3, cutoff=0.75)
    if close and difflib.SequenceMatcher(None, key, close[0]).ratio() >= 0.9:
        ids = cities.get(close[0]) or countries[close[0]]
        pid, _ = _pick(ids, country)
        if pid:
            return pid, label(pid), f"Closest match to {text!r}."
    hint = ""
    if close:
        names = {label(_pick(cities.get(c) or countries[c], None)[0]) for c in close}
        hint = " Did you mean: " + " / ".join(sorted(names)) + "?"
    raise ValueError(f"{text!r} is not in the list of places.{hint} A small town: give "
                     "the nearest town, or your country (city='France').")
