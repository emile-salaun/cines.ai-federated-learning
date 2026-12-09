"""Build the room map data: the places a participant can declare, and the Europe basemap.

Maintainers only, once (the output is committed; the workshop itself stays offline).
Sources:

- cities: GeoNames (CC BY 4.0, https://www.geonames.org), as packaged in the
  `geonamescache` wheel (version pinned below), so no GeoNames download is needed;
- countries and land: Natural Earth 1:50m admin-0 countries (public domain), downloaded
  next to the repository from
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson

From the repository root:

    uv run --with shapely --with geonamescache==3.0.2 python scripts/make_room_map.py \
        ne_50m_admin_0_countries.geojson

Writes:

- app/flworkshop/places_data.py: cities (Europe: 15,000 inhabitants and more, plus a few
  smaller research sites; elsewhere: capitals and cities of 1 million and more) and
  countries. Cities of 50,000 and more and countries also carry their names in
  other languages (Londres, München, Allemagne...).
- dashboard/europe-map.js: land and borders as one SVG path, in a Lambert azimuthal
  equal-area projection centred on Europe (as EPSG:3035, on a sphere). The dashboard
  projects the places with the same formula (`project` in dashboard/app.js).
"""

import json
import math
import re
import sys
import unicodedata
from pathlib import Path

import geonamescache
import numpy as np
import shapely
from shapely.geometry import box, shape

COUNTRIES_SRC = sys.argv[1]
ROOT = Path(__file__).resolve().parent.parent
PLACES_OUT = ROOT / "app" / "flworkshop" / "places_data.py"
MAP_OUT = ROOT / "dashboard" / "europe-map.js"

# Projection: centre (lon, lat) in degrees; map window in projected units (sphere of
# radius 1); width of the map in SVG pixels.
LON0, LAT0 = 10.0, 52.0
# The window is the box around these points (lon, lat), plus a margin: Cape St Vincent,
# Gibraltar, Malta, Crete, Cyprus, Kyiv, Moscow, the Arctic Circle, Shetland, Ireland.
WINDOW_POINTS = [(-9.0, 37.0), (-5.6, 36.0), (14.5, 35.8), (25.0, 34.8), (34.5, 34.6),
                 (30.5, 50.4), (37.6, 55.8), (25.0, 66.5), (-1.0, 60.5), (-10.5, 52.0)]
MARGIN = 0.03
WIDTH = 1000
EUROPE_POP, WORLD_POP, EXONYM_POP = 15_000, 1_000_000, 50_000
EUROPE_EXTRA = {"TR", "CY", "GE", "AM", "AZ"}   # GeoNames puts them in Asia
# Research sites under 15,000 inhabitants: (GeoNames name, country, name shown or None,
# extra aliases).
RESEARCH_SITES = [
    ("Saclay", "FR", None, ()),
    ("Bruyères-le-Châtel", "FR", None, ()),
    ("Bures-sur-Yvette", "FR", None, ()),
    ("Valbonne", "FR", "Valbonne Sophia Antipolis", ("Sophia Antipolis",)),
]
MAX_ALIASES = 200


def project(lon: float, lat: float) -> tuple[float, float]:
    """Lambert azimuthal equal-area, spherical, centred on (LON0, LAT0)."""
    lam, phi = math.radians(lon - LON0), math.radians(lat)
    phi0 = math.radians(LAT0)
    k = math.sqrt(2 / (1 + math.sin(phi0) * math.sin(phi)
                       + math.cos(phi0) * math.cos(phi) * math.cos(lam)))
    return (k * math.cos(phi) * math.sin(lam),
            k * (math.cos(phi0) * math.sin(phi) - math.sin(phi0) * math.cos(phi) * math.cos(lam)))


def norm(text: str) -> str:
    """Same rule as flworkshop.places.norm: lower case, no accents, no punctuation."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    words = re.sub(r"[^a-z0-9]+", " ", text).split()
    return " ".join("saint" if w == "st" else "sainte" if w == "ste" else w for w in words)


def slug(text: str) -> str:
    return norm(text).replace(" ", "-")


def aliases(props: dict, fields) -> list[str]:
    found = []
    for field in fields:
        for value in str(props.get(field) or "").split("|"):
            key = norm(value)
            if key and key not in found:
                found.append(key)
    return found


# -- countries -------------------------------------------------------------------------
countries_geo = json.loads(Path(COUNTRIES_SRC).read_text(encoding="utf-8"))["features"]
by_a3: dict[str, dict] = {}
countries = []
for f in countries_geo:
    p = f["properties"]
    iso2 = p["ISO_A2_EH"]
    if iso2 == "-99":
        continue
    by_a3[p["ADM0_A3"]] = p
    if any(c["id"] == iso2.lower() for c in countries):
        continue                         # overseas territories sharing a code
    countries.append({
        "id": iso2.lower(), "name": p["NAME_EN"], "country": p["NAME_EN"],
        "lat": p["LABEL_Y"], "lon": p["LABEL_X"],
        "aliases": aliases(p, ("NAME", "NAME_LONG", "NAME_EN", "NAME_FR", "NAME_DE",
                               "NAME_IT", "NAME_ES")) + [iso2.lower(), p["ISO_A3_EH"].lower()],
    })

# -- cities (GeoNames) ------------------------------------------------------------------
GN = Path(geonamescache.__file__).parent / "data"
gn_countries = json.loads((GN / "countries.json").read_text(encoding="utf-8"))
europe_cc = {cc for cc, c in gn_countries.items() if c["continentcode"] == "EU"} | EUROPE_EXTRA
capitals = {(c["capital"], cc) for cc, c in gn_countries.items()}
country_name = {c["id"].upper(): c["name"] for c in countries}
LATIN = re.compile(r"^[A-Za-zÀ-ɏ' .()-]+$")


def city_aliases(c: dict, exonyms: bool) -> list[str]:
    names = [c["name"], c.get("asciiname", "")]
    if exonyms:   # names in other Latin-script languages (Londres, München...)
        names += [n for n in c.get("alternatenames", []) if LATIN.match(n) and len(n) <= 40]
    found = []
    for n in names:
        key = norm(n)
        if key and key not in found:
            found.append(key)
    return found[:MAX_ALIASES]


def city_row(c: dict, extra: tuple = ()) -> dict | None:
    cc = c["countrycode"]
    if cc not in country_name:
        return None
    return {
        "id": f"{slug(c.get('asciiname') or c['name'])}-{cc.lower()}", "name": c["name"],
        "country": country_name[cc], "lat": c["latitude"], "lon": c["longitude"],
        "pop": c["population"],
        "aliases": city_aliases(c, c["population"] >= EXONYM_POP)
        + [norm(a) for a in extra],
    }


cities = []
for c in json.loads((GN / "cities15000.json").read_text(encoding="utf-8")).values():
    cc, pop = c["countrycode"], c["population"]
    keep = pop >= EUROPE_POP if cc in europe_cc else pop >= WORLD_POP or (c["name"], cc) in capitals
    if keep and (row := city_row(c)):
        cities.append(row)
small = json.loads((GN / "cities1000.json").read_text(encoding="utf-8")).values()
for name, cc, shown, extra in RESEARCH_SITES:
    match = [c for c in small if c["name"] == name and c["countrycode"] == cc]
    if not match:
        raise SystemExit(f"Research site not found in GeoNames: {name} ({cc})")
    row = city_row(max(match, key=lambda c: c["population"]), extra)
    row["name"] = shown or row["name"]
    cities.append(row)
cities.sort(key=lambda c: -c["pop"])     # first match = largest city
seen, unique = set(), []
for c in cities:
    if c["id"] not in seen:
        seen.add(c["id"])
        unique.append(c)

lines = [
    '"""Places a participant can declare for the room map. Generated, do not edit.',
    "",
    "Built by scripts/make_room_map.py. Cities: GeoNames (https://www.geonames.org), licensed",
    "under CC BY 4.0. Countries: Natural Earth 1:50m admin-0 (public domain). Cities are",
    "sorted by population, largest first.",
    "",
    "    id: (name, country, latitude, longitude, normalised aliases)",
    '"""',
    "",
    "CITIES = {",
]
for c in unique:
    lines.append(f"    {c['id']!r}: ({c['name']!r}, {c['country']!r}, {c['lat']:.2f}, "
                 f"{c['lon']:.2f}, {tuple(c['aliases'])!r}),")
lines += ["}", "", "COUNTRIES = {"]
for c in sorted(countries, key=lambda c: c["id"]):
    lines.append(f"    {c['id']!r}: ({c['name']!r}, {c['country']!r}, {c['lat']:.2f}, "
                 f"{c['lon']:.2f}, {tuple(c['aliases'])!r}),")
lines += ["}", ""]
PLACES_OUT.write_text("\n".join(lines), encoding="utf-8")

# -- basemap ---------------------------------------------------------------------------
xs, ys = zip(*(project(*c) for c in WINDOW_POINTS))
x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
dx, dy = (x1 - x0) * MARGIN, (y1 - y0) * MARGIN
x0, x1, y0, y1 = x0 - dx, x1 + dx, y0 - dy, y1 + dy
scale = WIDTH / (x1 - x0)
height = round((y1 - y0) * scale)
window = box(x0, y0, x1, y1)
LONLAT = box(-35.0, 20.0, 65.0, 80.0)    # rough cut first: far side of the globe left out


def project_all(coords: np.ndarray) -> np.ndarray:
    return np.array([project(lon, lat) for lon, lat in coords]).reshape(-1, 2)


def to_svg(coords: np.ndarray) -> np.ndarray:
    return np.column_stack([(coords[:, 0] - x0) * scale, (y1 - coords[:, 1]) * scale])


paths = []
for f in countries_geo:
    geom = shape(f["geometry"]).intersection(LONLAT)
    if geom.is_empty:
        continue
    geom = shapely.transform(geom, project_all).intersection(window)
    if geom.is_empty:
        continue
    geom = shapely.transform(geom, to_svg).simplify(0.6)
    polys = getattr(geom, "geoms", [geom])
    for poly in polys:
        if poly.geom_type != "Polygon" or poly.area < 2:
            continue
        for ring in [poly.exterior, *poly.interiors]:
            pts = [(round(x, 1), round(y, 1)) for x, y in ring.coords[:-1]]
            if len(pts) >= 3:
                paths.append("M" + "L".join(f"{x:g} {y:g}" for x, y in pts) + "Z")

data = {
    "width": WIDTH, "height": height,
    "proj": {"lon0": LON0, "lat0": LAT0, "x0": round(x0, 6), "y1": round(y1, 6),
             "scale": round(scale, 4)},
    "land": "".join(paths),
}
MAP_OUT.write_text(
    "/* Europe basemap for the Map view. Generated by scripts/make_room_map.py, do not edit.\n"
    " * Land and borders: Natural Earth 1:50m admin-0 countries (public domain). */\n"
    f"window.EUROPE_MAP = {json.dumps(data, separators=(',', ':'))};\n",
    encoding="utf-8")
print(f"{PLACES_OUT.relative_to(ROOT)}: {len(unique)} cities, {len(countries)} countries")
print(f"{MAP_OUT.relative_to(ROOT)}: {WIDTH} x {height} px, {MAP_OUT.stat().st_size // 1024} KB")
