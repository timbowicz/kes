"""Bouwt de kaartgeometrie voor de les Topografie Groningen.

Bronnen (in tools/raw/, niet in git):
  pdok.json           CBS-provinciegrenzen (PDOK WFS cbs/gebiedsindelingen/2023, provincie_gegeneraliseerd, EPSG:4326)
  vaarwegen.json      NWB Vaarwegen (PDOK WFS rws/nwbvaarwegen, vaarwegvakken, EPSG:4326)
  countries-10m.json  Natural Earth 1:10m via npm-pakket world-atlas@2.0.2 (alleen Duitsland)

Zee en water: alles wat geen land is. De wateren (Waddenzee, Eems, Dollard, Lauwersmeer) zijn
grove vlakken die hieronder met het land worden bijgesneden, zodat ze precies de kust volgen.

Uitvoer: topografie-groningen/map.js  (window.MAP = {...})
Draai:   python3 tools/build_map_groningen.py   (vereist: pip install shapely)
"""
import json, math, os
from shapely.geometry import shape, Polygon, MultiPolygon, Point, box, mapping
from shapely.ops import unary_union, polylabel

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "tools", "raw")
OUT = os.path.join(ROOT, "topografie-groningen", "map.js")

# Kaartuitsnede: Groningen met de Rottum-eilanden, de Dollard en een stukje Friesland/Drenthe/Duitsland
LON0, LON1 = 6.05, 7.33
LAT0, LAT1 = 52.82, 53.62
LATM = (LAT0 + LAT1) / 2
W = 1000
KX = W / ((LON1 - LON0) * math.cos(math.radians(LATM)))
H = round((LAT1 - LAT0) * KX)
FRAME = box(LON0 - 0.15, LAT0 - 0.15, LON1 + 0.15, LAT1 + 0.15)


def proj(lon, lat):
    x = (lon - LON0) * math.cos(math.radians(LATM)) * KX
    y = (LAT1 - lat) * KX
    return (round(x, 1), round(y, 1))


def dp(pts, tol):
    """Douglas-Peucker vereenvoudiging."""
    if len(pts) < 3:
        return pts
    (x1, y1), (x2, y2) = pts[0], pts[-1]
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy) or 1e-9
    best, idx = 0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        d = abs(dy * px - dx * py + x2 * y1 - y2 * x1) / L
        if d > best:
            best, idx = d, i
    if best > tol:
        return dp(pts[: idx + 1], tol)[:-1] + dp(pts[idx:], tol)
    return [pts[0], pts[-1]]


def ring_path(ring, tol=0.8):
    raw = [proj(*c[:2]) for c in ring]
    h = len(raw) // 2  # gesloten ring: in twee helften, anders valt DP samen
    pts = dp(raw[: h + 1], tol)[:-1] + dp(raw[h:], tol)
    if len(pts) < 4:
        return ""
    return "M" + "L".join(f"{x:g},{y:g}" for x, y in pts) + "Z"


def polys_of(g):
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if isinstance(g, MultiPolygon):
        return list(g.geoms)
    return [p for gg in g.geoms for p in polys_of(gg)]


def geom_path(g, tol=0.8, min_area=0.0):
    out = ""
    for p in polys_of(g):
        if p.area < min_area:
            continue
        out += ring_path(list(p.exterior.coords), tol)
        for r in p.interiors:
            out += ring_path(list(r.coords), tol)
    return out


def line_path(coords, tol=0.8):
    pts = dp([proj(*c[:2]) for c in coords], tol)
    return "M" + "L".join(f"{x:g},{y:g}" for x, y in pts)


def chain(segments):
    """Plak losse lijnstukken aan elkaar tot zo weinig mogelijk lijnen."""
    segs = [list(s) for s in segments]
    lines = []
    while segs:
        cur = segs.pop(0)
        grown = True
        while grown:
            grown = False
            for i, s in enumerate(segs):
                if s[0] == cur[-1]:
                    cur += s[1:]
                elif s[-1] == cur[0]:
                    cur = s[:-1] + cur
                elif s[0] == cur[0]:
                    cur = list(reversed(s))[:-1] + cur
                elif s[-1] == cur[-1]:
                    cur += list(reversed(s))[1:]
                else:
                    continue
                segs.pop(i)
                grown = True
                break
        lines.append(cur)
    return lines


def topo_country(path, cid):
    """Eén land uit een TopoJSON (world-atlas) als shapely-geometrie."""
    t = json.load(open(path))
    sx, sy = t["transform"]["scale"]
    tx, ty = t["transform"]["translate"]
    arcs = []
    for arc in t["arcs"]:
        x = y = 0
        pts = []
        for dx, dy in arc:
            x += dx; y += dy
            pts.append((x * sx + tx, y * sy + ty))
        arcs.append(pts)

    def ring(idx):
        pts = []
        for i in idx:
            a = arcs[i] if i >= 0 else list(reversed(arcs[~i]))
            pts += a if not pts else a[1:]
        return pts

    for g in t["objects"]["countries"]["geometries"]:
        if str(g.get("id")) == cid:
            polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
            parts = [Polygon(ring(p[0]), [ring(r) for r in p[1:]]).buffer(0) for p in polys]
            return unary_union([q for q in parts if q.intersects(FRAME)])
    raise SystemExit("land niet gevonden: " + cid)


# --- provincies (CBS) ---
prov = json.load(open(os.path.join(RAW, "pdok.json")))
pshapes = {}
for f in prov["features"]:
    name = f["properties"]["statnaam"]
    if name in ("Groningen", "Fryslân", "Drenthe"):
        pshapes[name] = shape(f["geometry"]).buffer(0)

# Duitsland (Natural Earth 1:10m, grover dan CBS): een fractie groter maken en ónder de provincies
# tekenen, zodat er langs de landsgrens geen zee-randjes ontstaan.
de = topo_country(os.path.join(RAW, "countries-10m.json"), "276").intersection(FRAME)
nl_land = unary_union(list(pshapes.values()))
de = de.buffer(0.004).difference(nl_land.buffer(-0.0005)).intersection(FRAME)

provinces = {"Duitsland": geom_path(de, min_area=2e-6)}
for name in ("Fryslân", "Drenthe", "Groningen"):
    provinces[name] = geom_path(pshapes[name].intersection(FRAME), min_area=1e-7)

land = unary_union([nl_land, de])
sea = FRAME.difference(land)

# --- eilanden (stukjes van de provincie Groningen) ---
def parts_in(g, bx):
    return unary_union([p for p in polys_of(g) if p.intersects(bx)])

islands_geo = {
    "rottumeroog": parts_in(pshapes["Groningen"], box(6.555, 53.515, 6.64, 53.55)),
    "rottumerplaat": parts_in(pshapes["Groningen"], box(6.45, 53.505, 6.545, 53.56)),
}
islands = {k: geom_path(v, tol=0.4) for k, v in islands_geo.items()}

# --- wateren: grove vlakken, bijgesneden met het land ---
# Grens Eems / Dollard: Punt van Reide - Pogum. Grens Waddenzee / Eems: vanaf Eemshaven naar Borkum.
# De Waddenzee houdt aan de noordkant op bij de eilanden (daarachter ligt de Noordzee).
P_REIDE, P_POGUM = (7.072, 53.300), (7.252, 53.318)
EEMSHAVEN, BORKUM_O = (6.84, 53.455), (6.88, 53.55)
regions = {
    "f": Polygon([(6.05, 53.30), (6.84, 53.30), EEMSHAVEN, (6.80, 53.53), (6.62, 53.548), (6.55, 53.545),
                  (6.48, 53.535), (6.40, 53.505), (6.30, 53.49), (6.15, 53.475), (6.05, 53.47)]),
    # Eems: de monding tussen Eemshaven en Borkum, en de brede rivier langs Delfzijl tot de Dollard.
    # Wat ten noorden van de Duitse kust (Krummhörn) ligt, is Duitse Waddenzee: niet meenemen.
    "c": Polygon([EEMSHAVEN, BORKUM_O, (7.00, 53.535), (7.10, 53.47), (7.40, 53.40), (7.40, 53.33),
                  P_POGUM, P_REIDE, (6.98, 53.27), (6.84, 53.30)]),
    "e": Polygon([P_REIDE, P_POGUM, (7.40, 53.33), (7.40, 53.10), (6.98, 53.10), (6.98, 53.27)]),
}
waters_geo = {}
# Lauwersmeer: het meer achter de dijk bij Lauwersoog (eigen stuk 'zee' binnen het land)
for comp in polys_of(sea):
    if comp.contains(Point(6.22, 53.36)) or comp.contains(Point(6.20, 53.33)):
        waters_geo["b"] = comp
if "b" not in waters_geo:
    raise SystemExit("Lauwersmeer niet gevonden als los water")
for k, reg in regions.items():
    g = sea.intersection(reg).difference(waters_geo["b"])
    # alleen flinke stukken (geen sloten en meertjes die toevallig in het vlak vallen)
    g = unary_union([p for p in polys_of(g) if p.area > 2e-4])
    waters_geo[k] = g
for k, g in waters_geo.items():
    print("water", k, round(g.area, 4), len(polys_of(g)))
waters = {k: geom_path(v, tol=0.8, min_area=2e-5) for k, v in waters_geo.items()}

# --- kanalen (NWB Vaarwegen) ---
vw = json.load(open(os.path.join(RAW, "vaarwegen.json")))
groups = {"a": "Winschoterdiep", "d": "Van Starkenborghkanaal", "g": "Eemskanaal"}
canals = {}
for key, name in groups.items():
    segs = []
    for f in vw["features"]:
        if f["properties"]["vwgNaam"] != name:
            continue
        g = f["geometry"]
        for ln in (g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]):
            segs.append([tuple(round(v, 7) for v in c[:2]) for c in ln])
    lines = [l for l in chain(segs) if len(l) > 1]
    canals[key] = "".join(line_path(l) for l in lines)

# --- plaatsen (kern van de plaats) ---
places = {
    "hoogkerk": (6.5020, 53.2135),
    "bedum": (6.6010, 53.3010),
    "appingedam": (6.8580, 53.3210),
    "zuidhorn": (6.4040, 53.2460),
    "veendam": (6.8770, 53.1060),
    "musselkanaal": (7.0130, 52.9330),
    "groningen": (6.5670, 53.2190),
    "hoogezand-sappemeer": (6.7700, 53.1620),
    "ter-apel": (7.0660, 52.8770),
    "oude-pekela": (7.0090, 53.1040),
    "winschoten": (7.0340, 53.1440),
    "winsum": (6.5190, 53.3300),
    "delfzijl": (6.9200, 53.3290),
    "leek": (6.3790, 53.1610),
    "stadskanaal": (6.9500, 52.9900),
    "haren": (6.6060, 53.1720),
}
for k, (lon, lat) in places.items():
    assert pshapes["Groningen"].contains(Point(lon, lat)), k
points = {k: proj(*v) for k, v in places.items()}

labels = {
    "Friesland": proj(6.17, 53.17),
    "Drenthe": proj(6.55, 52.90),
    "Duitsland": proj(7.24, 53.03),
}

# plek van de letters op de toetskaart (zoals op het werkblad)
want = {
    "rottumeroog": (6.64, 53.527),
    "rottumerplaat": (6.445, 53.567),
    "a": (6.70, 53.192),
    "b": (6.215, 53.37),
    "c": (6.985, 53.43),
    "d": (6.30, 53.272),
    "e": (7.17, 53.255),
    "f": (6.40, 53.455),
    "g": (6.74, 53.29),
}
want["b"] = tuple(polylabel(max(polys_of(waters_geo["b"]), key=lambda p: p.area), 0.001).coords[0])
for k in ("b", "c", "e", "f"):
    if not waters_geo[k].contains(Point(want[k])):
        rp = waters_geo[k].representative_point()
        print("let op: label", k, "ligt niet in het water, verplaatst naar", round(rp.x, 3), round(rp.y, 3))
        want[k] = (rp.x, rp.y)
tags = {k: proj(*v) for k, v in want.items()}

# Beeld bij openen: Groningen met de eilanden, het Lauwersmeer en de Dollard
v0, v1 = proj(6.05, 53.605), proj(7.31, 52.835)
view = [v0[0], v0[1], round(v1[0] - v0[0], 1), round(v1[1] - v0[1], 1)]

out = {
    "view": view,
    "bron": "© CBS/PDOK, RWS/PDOK NWB Vaarwegen, Natural Earth.",
    "width": W,
    "height": H,
    "sea": True,
    "abroad": "Duitsland",
    "provinces": provinces,
    "focus": "Groningen",
    "canals": canals,
    "islands": islands,
    "waters": waters,
    "points": points,
    "labels": labels,
    "tags": tags,
}
with open(OUT, "w") as fh:
    fh.write("// Gegenereerd door tools/build_map_groningen.py. Niet met de hand aanpassen.\n")
    fh.write("// Bronnen: CBS/PDOK provinciegrenzen, RWS/PDOK NWB Vaarwegen, Natural Earth (Duitsland).\n")
    fh.write("window.MAP = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
print("ok", OUT, W, "x", H, os.path.getsize(OUT), "bytes")
