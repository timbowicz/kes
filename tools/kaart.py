"""Bouwt de kaart (map.js) van een topografie-les uit haar kaart.json.

  python3 tools/kaart.py groningen        # topografie-groningen/kaart.json -> topografie-groningen/map.js
  python3 tools/kaart.py --alle           # alle lessen opnieuw

Eerst één keer: python3 tools/bronnen.py (ruwe data) en pip install shapely.

kaart.json (alle coördinaten als [lon, lat]):
  provincie   CBS-naam van de les-provincie (krijgt de groene kleur), bijv. "Groningen", "Fryslân"
  uitsnede    [lon0, lat0, lon1, lat1]  het stuk aarde dat in de kaart zit
  beeld       [lon0, lat0, lon1, lat1]  wat je ziet bij openen (weglaten = automatisch: provincie + plekken)
  zee         true = achtergrond is zee (kustprovincies); false = achtergrond grijs
  labels      {"Friesland": [lon, lat], ...}  grijze namen van buren (weglaten = automatisch)
  plaatsen    {"id": [lon, lat]}  ontbreekt een plaats, dan zoekt het script hem op bij PDOK
              (naam uit data.js) en schrijft de gevonden plek hier terug. Controleer die even.
  kanalen     {"id": ["naam in NWB Vaarwegen", ...]}  meerdere namen worden één lijn
  eilanden    {"id": [lon0, lat0, lon1, lat1]}  stukjes Nederland die (deels) in dit vak liggen
  wateren     {"id": {"meer": [lon, lat]}}   los water binnen het land (bijv. Lauwersmeer): het
                                             stuk water waar dit punt in ligt
              {"id": {"vlak": [[lon, lat], ...]}}  grof vlak; wordt bijgesneden met het land, dus de
                                             randen over land mogen slordig zijn
  ruggen      {"id": [[lon, lat], ...]}  brede bruine strook (zandrug, zoals de Hondsrug)
  tags        {"id": [lon, lat]}  waar letter/naam staat (weglaten = automatisch)

Welke soort elk item is (plaats, kanaal, eiland, water, rug) staat in data.js; dit script controleert
dat elk item uit data.js een vorm op de kaart heeft.
"""
import json, math, os, re, subprocess, sys, urllib.parse, urllib.request
from shapely.geometry import shape, Polygon, MultiPolygon, Point, box
from shapely.ops import unary_union, polylabel

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "tools", "raw")
LANDEN = {"Duitsland": "276", "België": "056"}  # Natural Earth / ISO-nummers
KINDERNAAM = {"Fryslân": "Friesland"}
SOORT_LAAG = {"plaats": "plaatsen", "kanaal": "kanalen", "eiland": "eilanden", "water": "wateren", "rug": "ruggen"}


# ---------------------------------------------------------------- hulpjes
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


def polys_of(g):
    if g.is_empty:
        return []
    if isinstance(g, Polygon):
        return [g]
    if isinstance(g, MultiPolygon):
        return list(g.geoms)
    return [p for gg in getattr(g, "geoms", []) for p in polys_of(gg)]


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


def topo_landen(path, ids, frame):
    """Landen uit een TopoJSON (world-atlas) als shapely-geometrie, alleen wat in het kader valt."""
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

    out = {}
    for g in t["objects"]["countries"]["geometries"]:
        naam = next((n for n, i in ids.items() if str(g.get("id")) == i), None)
        if not naam:
            continue
        polys = g["arcs"] if g["type"] == "MultiPolygon" else [g["arcs"]]
        parts = [Polygon(ring(p[0]), [ring(r) for r in p[1:]]).buffer(0) for p in polys]
        geo = unary_union([q for q in parts if q.intersects(frame)])
        if not geo.is_empty:
            out[naam] = geo.intersection(frame)
    return out


def lees_les(lesdir):
    """data.js uitlezen met node (het is gewoon JavaScript)."""
    js = "global.window={};require(%s);process.stdout.write(JSON.stringify(window.LESSON))" % json.dumps(os.path.abspath(os.path.join(lesdir, "data.js")))
    return json.loads(subprocess.run(["node", "-e", js], check=True, capture_output=True, text=True).stdout)


def zoek_plaats(naam, provincie, _kernen=[]):
    """Middelpunt van een plaats. Eerst de CBS-bevolkingskernen (middelpunt van de bebouwde kom), dan de
    PDOK-locatieserver (woonplaats). Geeft ([lon, lat], waar gevonden) of (None, None)."""
    norm = lambda s: re.sub(r"[^a-z]", "", (s or "").lower())
    if not _kernen:
        _kernen += json.load(open(os.path.join(RAW, "kernen.json")))
    want = norm(naam)
    for k in _kernen:
        if k["provincie"] != provincie:
            continue
        kaal = re.sub(r"\s*\(.*?\)", "", k["naam"]).replace("Groot - ", "")  # "Winsum (Gr.)", "Groot - Groningen"
        delen = [kaal] + re.split(r"\s*/\s*", kaal)  # "Veendam/Wildervank"
        if want in (norm(d) for d in delen):
            return [round(k["ll"][0], 4), round(k["ll"][1], 4)], "CBS-kern " + k["naam"]
    q = {"q": naam, "fq": "type:woonplaats", "rows": 10, "fl": "weergavenaam,woonplaatsnaam,provincienaam,centroide_ll"}
    try:
        with urllib.request.urlopen("https://api.pdok.nl/bzk/locatieserver/search/v3_1/free?" + urllib.parse.urlencode(q), timeout=30) as r:
            docs = json.load(r)["response"]["docs"]
    except OSError:
        docs = []
    for d in docs:  # ook "Haren Gn" voor Haren
        if d.get("provincienaam") == provincie and norm(d["woonplaatsnaam"]).startswith(want):
            lon, lat = map(float, re.findall(r"[-\d.]+", d["centroide_ll"]))
            return [round(lon, 4), round(lat, 4)], "PDOK-woonplaats " + d["weergavenaam"] + " (middelpunt van het hele gebied!)"
    return None, None


def schrijf_json(pad, data):
    """Leesbaar: inspringen, maar coördinatenlijstjes op één regel."""
    txt = json.dumps(data, ensure_ascii=False, indent=2)
    txt = re.sub(r"\[([^\[\]{}]*)\]", lambda m: "[" + ", ".join(x.strip() for x in m.group(1).split(",")) + "]"
                 if "\n" in m.group(1) else m.group(0), txt)  # lijstjes van getallen/namen op één regel
    txt = re.sub(r"\[\s+((?:\[[^\[\]]*\],?\s*)+)\]", lambda m: "[" + re.sub(r"\s+", " ", m.group(1)).strip() + "]", txt)
    with open(pad, "w") as fh:
        fh.write(txt + "\n")


# ---------------------------------------------------------------- bouwen
def bouw(les):
    lesdir = os.path.join(ROOT, "topografie-" + les)
    cfgpad = os.path.join(lesdir, "kaart.json")
    cfg = json.load(open(cfgpad))
    lesson = lees_les(lesdir)
    items = lesson["items"]
    fouten, let_op = [], []

    LON0, LAT0, LON1, LAT1 = cfg["uitsnede"]
    LATM = (LAT0 + LAT1) / 2
    W = 1000
    KX = W / ((LON1 - LON0) * math.cos(math.radians(LATM)))
    H = round((LAT1 - LAT0) * KX)
    frame = box(LON0 - 0.15, LAT0 - 0.15, LON1 + 0.15, LAT1 + 0.15)

    def proj(lon, lat):
        return (round((lon - LON0) * math.cos(math.radians(LATM)) * KX, 1), round((LAT1 - lat) * KX, 1))

    def ring_path(ring, tol):
        raw = [proj(*c[:2]) for c in ring]
        h = len(raw) // 2  # gesloten ring: in twee helften, anders valt DP samen
        pts = dp(raw[: h + 1], tol)[:-1] + dp(raw[h:], tol)
        return "M" + "L".join(f"{x:g},{y:g}" for x, y in pts) + "Z" if len(pts) >= 4 else ""

    def geom_path(g, tol=0.8, min_area=0.0):
        out = ""
        for p in polys_of(g):
            if p.area >= min_area:
                out += ring_path(list(p.exterior.coords), tol) + "".join(ring_path(list(r.coords), tol) for r in p.interiors)
        return out

    def line_path(coords, tol=0.8):
        return "M" + "L".join(f"{x:g},{y:g}" for x, y in dp([proj(*c[:2]) for c in coords], tol))

    # --- land: provincies (CBS) en buurlanden (Natural Earth, grover: een fractie groter en eronder) ---
    prov = {}
    for f in json.load(open(os.path.join(RAW, "provincies.json")))["features"]:
        g = shape(f["geometry"]).buffer(0)
        if g.intersects(frame):
            prov[f["properties"]["statnaam"]] = g.intersection(frame)
    if cfg["provincie"] not in prov:
        raise SystemExit(f"provincie {cfg['provincie']!r} niet in de uitsnede. Bekend: {sorted(prov)}")
    nl = unary_union(list(prov.values()))
    landen = {n: g.buffer(0.004).difference(nl.buffer(-0.0005)).intersection(frame)
              for n, g in topo_landen(os.path.join(RAW, "landen-10m.json"), LANDEN, frame).items()}
    provinces = {n: geom_path(g, min_area=2e-6) for n, g in landen.items()}
    focus = cfg["provincie"]
    for n in sorted(prov, key=lambda n: n == focus):  # les-provincie als laatste: bovenop
        provinces[n] = geom_path(prov[n], min_area=1e-7)
    land = unary_union([nl] + list(landen.values()))
    sea = frame.difference(land)

    # --- plaatsen (zo nodig opzoeken en terugschrijven) ---
    plaatsen = cfg.setdefault("plaatsen", {})
    nieuw = False
    for it in items:
        if it.get("type", "plaats") == "plaats" and it["id"] not in plaatsen:
            ll, gevonden = zoek_plaats(it["name"], focus)
            if ll:
                plaatsen[it["id"]] = ll
                nieuw = True
                print(f"opgezocht: {it['name']} -> {gevonden} {ll}  (controleer!)")
            else:
                fouten.append(f"plaats {it['name']!r} niet gevonden (CBS-kernen, PDOK): zet [lon, lat] in kaart.json bij plaatsen.{it['id']}")
    if nieuw:
        volgorde = [it["id"] for it in items]
        cfg["plaatsen"] = dict(sorted(plaatsen.items(), key=lambda kv: volgorde.index(kv[0]) if kv[0] in volgorde else 999))
        plaatsen = cfg["plaatsen"]
        schrijf_json(cfgpad, cfg)
    for k, ll in plaatsen.items():
        if not prov[focus].contains(Point(ll)):
            let_op.append(f"plaats {k} ligt buiten {focus}")
    points = {k: proj(*v) for k, v in plaatsen.items()}

    # --- kanalen (NWB Vaarwegen) ---
    vw = json.load(open(os.path.join(RAW, "vaarwegen.json")))["features"]
    canals = {}
    for key, namen in cfg.get("kanalen", {}).items():
        segs = []
        for f in vw:
            if f["properties"]["vwgNaam"] in namen and f["geometry"]:
                g = f["geometry"]
                for ln in (g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]):
                    segs.append([tuple(round(v, 7) for v in c[:2]) for c in ln])
        if not segs:
            fouten.append(f"kanaal {key}: {namen} niet gevonden in NWB Vaarwegen")
            continue
        canals[key] = "".join(line_path(l) for l in chain(segs) if len(l) > 1)

    # --- eilanden ---
    islands_geo = {}
    for key, bx in cfg.get("eilanden", {}).items():
        g = unary_union([p for p in polys_of(nl) if p.intersects(box(*bx))])
        if g.is_empty:
            fouten.append(f"eiland {key}: geen land in vak {bx}")
        islands_geo[key] = g
    islands = {k: geom_path(v, tol=0.4) for k, v in islands_geo.items()}

    # --- wateren ---
    waters_geo = {}
    specs = cfg.get("wateren", {})
    for key, spec in specs.items():
        if "meer" in spec:
            comp = [p for p in polys_of(sea) if p.contains(Point(spec["meer"]))]
            if not comp:
                fouten.append(f"water {key}: punt {spec['meer']} ligt niet in los water (op land of in zee?)")
                continue
            waters_geo[key] = comp[0]
    meren = unary_union(list(waters_geo.values())) if waters_geo else None
    for key, spec in specs.items():
        if "vlak" in spec:
            g = sea.intersection(Polygon(spec["vlak"]))
            if meren is not None:
                g = g.difference(meren)
            # alleen flinke stukken: geen sloten en meertjes die toevallig in het vlak vallen
            g = unary_union([p for p in polys_of(g) if p.area > spec.get("min", 2e-4)])
            if g.is_empty:
                fouten.append(f"water {key}: vlak bevat geen water")
                continue
            waters_geo[key] = g
    waters = {k: geom_path(v, tol=0.8, min_area=2e-5) for k, v in waters_geo.items()}

    # --- ruggen ---
    ridges = {k: "M" + "L".join(f"{x:g},{y:g}" for x, y in (proj(*c) for c in pts)) for k, pts in cfg.get("ruggen", {}).items()}

    # --- letters/namen op de kaart ---
    tags = {k: proj(*v) for k, v in cfg.get("tags", {}).items()}
    for k, g in waters_geo.items():
        if k in cfg.get("tags", {}):
            if not g.contains(Point(cfg["tags"][k])):
                let_op.append(f"tag {k} ligt niet in het water")
        else:
            p = polylabel(max(polys_of(g), key=lambda p: p.area), 0.001)
            tags[k] = proj(p.x, p.y)
    for k, g in islands_geo.items():
        if k not in tags and not g.is_empty:
            x0, y0, x1, y1 = g.bounds
            tags[k] = proj((x0 + x1) / 2, y1 + 0.012)  # net boven het eiland

    # --- grijze namen van de buren: zelf gekozen, of automatisch midden in het zichtbare stuk ---
    if "labels" in cfg:
        labels = {k: proj(*v) for k, v in cfg["labels"].items()}
    else:
        zicht = box(*(cfg.get("beeld") or cfg["uitsnede"]))
        labels = {}
        for n, g in list(prov.items()) + list(landen.items()):
            stuk = max(polys_of(g.intersection(zicht)), key=lambda p: p.area, default=None)
            if n != focus and stuk is not None and stuk.area > 0.03 * zicht.area:
                p = polylabel(stuk, 0.002)
                labels[KINDERNAAM.get(n, n)] = proj(p.x, p.y)

    # --- controle tegen data.js ---
    lagen = {"plaatsen": points, "kanalen": canals, "eilanden": islands, "wateren": waters, "ruggen": ridges}
    for it in items:
        soort = it.get("type", "plaats")
        if soort not in SOORT_LAAG:
            fouten.append(f"{it['id']}: onbekende soort {soort!r}")
        elif it["id"] not in lagen[SOORT_LAAG[soort]]:
            fouten.append(f"{it['id']} ({it['name']}, {soort}): geen vorm in kaart.json onder {SOORT_LAAG[soort]}")
    ids = {it["id"] for it in items}
    for laag, d in lagen.items():
        for k in d:
            if k not in ids:
                let_op.append(f"{laag}.{k} staat in kaart.json maar niet in data.js")

    for m in let_op:
        print("let op:", m)
    if fouten:
        for m in fouten:
            print("FOUT:", m)
        raise SystemExit(f"{les}: niet gebouwd ({len(fouten)} fouten)")

    bronnen = ["© CBS/PDOK"] + (["RWS/PDOK NWB Vaarwegen"] if canals else []) + (["Natural Earth"] if landen else [])
    out = {"width": W, "height": H, "focus": focus, "sea": bool(cfg.get("zee")), "abroad": sorted(landen),
           "bron": ", ".join(bronnen) + ".", "provinces": provinces, "canals": canals, "islands": islands,
           "waters": waters, "ridges": ridges, "points": points, "labels": labels,
           "tags": tags}
    if cfg.get("beeld"):
        a, b = proj(cfg["beeld"][0], cfg["beeld"][3]), proj(cfg["beeld"][2], cfg["beeld"][1])
        out["view"] = [a[0], a[1], round(b[0] - a[0], 1), round(b[1] - a[1], 1)]
    pad = os.path.join(lesdir, "map.js")
    with open(pad, "w") as fh:
        fh.write(f"// Gegenereerd door tools/kaart.py uit kaart.json. Niet met de hand aanpassen.\n")
        fh.write(f"// Bronnen: {out['bron']}\n")
        fh.write("window.MAP = " + json.dumps(out, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"ok {les}: {W}x{H}, {len(items)} items, {os.path.getsize(pad)} bytes")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    if args == ["--alle"]:
        args = sorted(d[len("topografie-"):] for d in os.listdir(ROOT)
                      if d.startswith("topografie-") and os.path.exists(os.path.join(ROOT, d, "kaart.json")))
    for les in args:
        bouw(les)
