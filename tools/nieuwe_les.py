"""Zet een nieuwe topografie-les klaar.

  python3 tools/nieuwe_les.py friesland

Maakt topografie-friesland/ met index.html, manifest, een data.js-sjabloon en een kaart.json met een
uitsnede rond de provincie, en zet de les bovenaan in lessen.js. Daarna:
  1. Vul data.js met de namen van het werkblad (zie de uitleg bovenin data.js).
  2. Vul kaart.json aan: kanalen, eilanden, wateren (plaatsen zoekt tools/kaart.py zelf op).
  3. python3 tools/kaart.py friesland   (bouwt map.js en meldt wat er nog mist)
  4. node tools/check.js                (controleert alle lessen)
  5. python3 tools/versie.py            (cache-versie omhoog)
"""
import datetime, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "tools", "raw")
sys.path.insert(0, os.path.join(ROOT, "tools"))

# sleutel -> (CBS-naam, naam voor kinderen, ligt aan zee)
PROVINCIES = {
    "groningen": ("Groningen", "Groningen", True), "friesland": ("Fryslân", "Friesland", True),
    "drenthe": ("Drenthe", "Drenthe", False), "overijssel": ("Overijssel", "Overijssel", False),
    "flevoland": ("Flevoland", "Flevoland", True), "gelderland": ("Gelderland", "Gelderland", False),
    "utrecht": ("Utrecht", "Utrecht", False), "noord-holland": ("Noord-Holland", "Noord-Holland", True),
    "zuid-holland": ("Zuid-Holland", "Zuid-Holland", True), "zeeland": ("Zeeland", "Zeeland", True),
    "noord-brabant": ("Noord-Brabant", "Noord-Brabant", False), "limburg": ("Limburg", "Limburg", False),
}
MAANDEN = "januari februari maart april mei juni juli augustus september oktober november december".split()

if len(sys.argv) != 2 or sys.argv[1] not in PROVINCIES:
    raise SystemExit(__doc__ + "\nKies uit: " + ", ".join(PROVINCIES))
key = sys.argv[1]
cbs, naam, zee = PROVINCIES[key]
les_id = "topografie-" + key
lesdir = os.path.join(ROOT, les_id)
if os.path.exists(lesdir):
    raise SystemExit(f"{les_id}/ bestaat al")
os.makedirs(lesdir)


def schrijf(pad, txt):
    with open(os.path.join(lesdir, pad), "w") as fh:
        fh.write(txt)


versie = datetime.datetime.now().strftime("%Y%m%d%H%M")
schrijf("index.html", f"""<!doctype html>
<html lang="nl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, viewport-fit=cover">
<title>Topografie {naam}</title>
<meta name="description" content="Oefen de topografie van {naam}: waar ligt het en hoe schrijf je het?">
<meta name="robots" content="noindex">
<meta name="theme-color" content="#e6f3ff">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="{naam}">
<link rel="apple-touch-icon" href="../shared/icon-180.png">
<link rel="icon" href="../shared/icon.svg" type="image/svg+xml">
<link rel="manifest" href="manifest.webmanifest">
<link rel="stylesheet" href="../shared/kes.css?v={versie}">
</head>
<body>
<main id="app"></main>
<noscript>Zet JavaScript aan om te oefenen.</noscript>
<script src="map.js?v={versie}"></script>
<script src="data.js?v={versie}"></script>
<script src="../shared/speler.js?v={versie}"></script>
<script src="../shared/topo.js?v={versie}"></script>
</body>
</html>
""")
schrijf("manifest.webmanifest", json.dumps({
    "name": f"Topografie {naam}", "short_name": naam, "start_url": "./", "scope": "../", "display": "standalone",
    "background_color": "#e6f3ff", "theme_color": "#e6f3ff",
    "icons": [{"src": "../shared/icon-512.png", "sizes": "512x512", "type": "image/png"},
              {"src": "../shared/icon-180.png", "sizes": "180x180", "type": "image/png"}]}, ensure_ascii=False, indent=2) + "\n")

schrijf("data.js", f"""// Lesinhoud: Topografie {naam} (werkblad: ...).
// Volgorde = volgorde op de oefentoets (zoals op het werkblad).
// id    = vaste sleutel (kleine letters, streepjes). Hoort bij een vorm in kaart.json. Niet meer veranderen
//         als er al geoefend is: de voortgang hangt eraan.
// nr    = nummer of letter op het werkblad.
// type  = plaats (weglaten) / kanaal / water / eiland / rug.
// name  = spelling zoals op het werkblad.
// ook   = andere schrijfwijzen die ook goed zijn.
// spel  = de naam met [lastige stukjes] tussen haken (die worden gekleurd).
// tip   = spellingtip.          fout = 3 veelgemaakte fouten, voor de spellingspeurder.
// feit  = weetje (kort, voor kinderen).
// zwak  = begint met minder sterren (lange of lastige namen).
// size  = "hoofdstad" (grote stip) of "stad" (open rondje), zoals op het werkblad.
// groep = kopje op de oefentoets, als het werkblad soorten door elkaar zet (bijv. "Water en kanalen").
window.LESSON = {{
  id: "{les_id}",
  title: "Topografie {naam}",
  region: "{naam}",
  items: [
    // {{ id: "voorbeeld", nr: "1", name: "Voorbeeld", spel: "Voor[b]eeld", tip: "...", fout: ["...", "...", "..."], feit: "..." }},
  ],
}};
""")

# uitsnede: provincie + een rand
from shapely.geometry import shape
prov = next(shape(f["geometry"]) for f in json.load(open(os.path.join(RAW, "provincies.json")))["features"]
            if f["properties"]["statnaam"] == cbs)
x0, y0, x1, y1 = prov.bounds
mx, my = (x1 - x0) * 0.06, (y1 - y0) * 0.06
r = lambda v: round(v, 2)
import kaart
kaart.schrijf_json(os.path.join(lesdir, "kaart.json"), {
    "provincie": cbs,
    "uitsnede": [r(x0 - mx), r(y0 - my), r(x1 + mx), r(y1 + my)],
    "zee": zee,
    "kanalen": {}, "eilanden": {}, "wateren": {}, "plaatsen": {},
})

# bovenaan in lessen.js
pad = os.path.join(ROOT, "lessen.js")
txt = open(pad).read()
nu = datetime.date.today()
regel = (f'  {{ id: "{les_id}", emoji: "🗺️", titel: "Topografie {naam}", aantal: 0, wanneer: "Aardrijkskunde · {MAANDEN[nu.month - 1]} {nu.year}",\n'
         f'    tekst: "... Waar ligt het en hoe schrijf je het?" }},\n')
txt = txt.replace("window.LESSEN = [\n", "window.LESSEN = [\n" + regel, 1)
open(pad, "w").write(txt)
print(f"klaar: {les_id}/ en lessen.js. Nu data.js en kaart.json vullen, dan: python3 tools/kaart.py {key}")
