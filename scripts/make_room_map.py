"""Build the room map data: the places a participant can declare, and the Europe basemap.

Maintainers only, once (the output is committed; the workshop itself stays offline).
Download the two Natural Earth files (public domain) next to the repository:

    https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_10m_populated_places.geojson
    https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_countries.geojson

then, from the repository root:

    uv run --with shapely python scripts/make_room_map.py \
        ne_10m_populated_places.geojson ne_50m_admin_0_countries.geojson

Writes:

- app/flworkshop/places_data.py: cities (Europe: 100,000 inhabitants and more, France:
  40,000 and more; elsewhere: capitals and cities of 2 million and more) and countries,
  with their names in English, French, German, Italian and Spanish.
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

import numpy as np
import shapely
from shapely.geometry import box, shape

PLACES_SRC, COUNTRIES_SRC = sys.argv[1], sys.argv[2]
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
EUROPE_POP, FRANCE_POP, WORLD_POP = 100_000, 40_000, 2_000_000
EUROPE_EXTRA = {"TUR", "CYP", "GEO", "ARM", "AZE"}
ALIAS_FIELDS = ("NAME", "NAMEASCII", "NAME_EN", "NAME_FR", "NAME_DE", "NAME_IT", "NAME_ES")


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
continent: dict[str, str] = {}
countries = []
for f in countries_geo:
    p = f["properties"]
    iso2 = p["ISO_A2_EH"]
    continent[p["ADM0_A3"]] = p["CONTINENT"]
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

# -- cities ----------------------------------------------------------------------------
cities = []
for f in json.loads(Path(PLACES_SRC).read_text(encoding="utf-8"))["features"]:
    p = f["properties"]
    country = by_a3.get(p["ADM0_A3"]) or by_a3.get(p["SOV_A3"])
    if country is None:
        continue
    pop = p["POP_MAX"] or 0
    europe = continent.get(p["ADM0_A3"]) == "Europe" or p["ADM0_A3"] in EUROPE_EXTRA
    keep = (pop >= FRANCE_POP if p["ADM0_A3"] == "FRA"
            else pop >= EUROPE_POP or p["ADM0CAP"] == 1 if europe
            else p["ADM0CAP"] == 1 or pop >= WORLD_POP)
    if not keep:
        continue
    iso2 = country["ISO_A2_EH"].lower()
    cities.append({
        "id": f"{slug(p['NAMEASCII'] or p['NAME'])}-{iso2}", "name": p["NAME_EN"] or p["NAME"],
        "country": country["NAME_EN"], "lat": p["LATITUDE"], "lon": p["LONGITUDE"],
        "pop": pop, "aliases": aliases(p, ALIAS_FIELDS),
    })
cities.sort(key=lambda c: -c["pop"])     # first match = largest city
seen, unique = set(), []
for c in cities:
    if c["id"] not in seen:
        seen.add(c["id"])
        unique.append(c)

lines = [
    '"""Places a participant can declare for the room map. Generated, do not edit.',
    "",
    "Built by scripts/make_room_map.py from Natural Earth (public domain): 1:10m populated",
    "places and 1:50m admin-0 countries. Cities are sorted by population, largest first.",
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
