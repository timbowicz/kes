"""Haalt de ruwe kaartdata op voor álle topografie-lessen (heel Nederland, één keer).

  python3 tools/bronnen.py          # alleen wat nog ontbreekt
  python3 tools/bronnen.py --opnieuw

Komt in tools/raw/ (niet in git):
  provincies.json   CBS-provinciegrenzen, gegeneraliseerd (PDOK WFS cbs/gebiedsindelingen)
  vaarwegen.json    NWB Vaarwegen, alle vaarwegvakken met naam (PDOK WFS rws/nwbvaarwegen)
  landen-10m.json   Natural Earth 1:10m landen (npm-pakket world-atlas), voor Duitsland en België
  kernen.json       CBS-bevolkingskernen 2021: naam, provincie en middelpunt van de bebouwde kom
                    (PDOK OGC API cbs/bevolkingskernen-2021). Hiermee vindt tools/kaart.py plaatsen.

Netwerk: service.pdok.nl, api.pdok.nl en de npm-registry.
"""
import json, os, shutil, subprocess, sys, tarfile, tempfile, urllib.parse, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "tools", "raw")
OPNIEUW = "--opnieuw" in sys.argv


def wfs(base, typename, extra=None, page=1000):
    """Alle features van een WFS-laag, in pagina's."""
    feats, start = [], 0
    while True:
        q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": typename,
             "outputFormat": "application/json", "srsName": "EPSG:4326", "count": page, "startIndex": start}
        q.update(extra or {})
        with urllib.request.urlopen(base + "?" + urllib.parse.urlencode(q), timeout=180) as r:
            d = json.load(r)
        feats += d["features"]
        print(f"  {typename}: {len(feats)}")
        if len(d["features"]) < page:
            return {"type": "FeatureCollection", "features": feats}
        start += page


def rd_naar_wgs84(x, y):
    """Rijksdriehoek (EPSG:28992) naar lon/lat, benaderingsformule van Schreutelkamp & Strang van Hees (~1 m)."""
    dx, dy = (x - 155000) * 1e-5, (y - 463000) * 1e-5
    lat = 52.15517440 + (3235.65389 * dy - 32.58297 * dx ** 2 - 0.24750 * dy ** 2 - 0.84978 * dx ** 2 * dy
                         - 0.06550 * dy ** 3 - 0.01709 * dx ** 2 * dy ** 2 - 0.00738 * dx + 0.00530 * dx ** 4
                         - 0.00039 * dx ** 2 * dy ** 3 + 0.00033 * dx ** 4 * dy - 0.00012 * dx * dy) / 3600
    lon = 5.38720621 + (5260.52916 * dx + 105.94684 * dx * dy + 2.45656 * dx * dy ** 2 - 0.81885 * dx ** 3
                        + 0.05594 * dx * dy ** 3 - 0.05607 * dx ** 3 * dy + 0.01199 * dy - 0.00256 * dx ** 3 * dy ** 2
                        + 0.00128 * dx * dy ** 4 + 0.00022 * dy ** 2 - 0.00022 * dx ** 2 + 0.00026 * dx ** 5) / 3600
    return round(lon, 5), round(lat, 5)


def kernen():
    url = "https://api.pdok.nl/cbs/bevolkingskernen-2021/ogc/v1/collections/bevolkingskernen/items?f=json&limit=1000"
    out = []
    while url:
        with urllib.request.urlopen(url, timeout=300) as r:
            d = json.load(r)
        for f in d["features"]:
            p = f["properties"]
            out.append({"naam": p["naam_2021"], "provincie": p["provincie"], "ll": rd_naar_wgs84(p["x_kern"], p["y_kern"])})
        print(f"  kernen: {len(out)}")
        url = next((l["href"] for l in d["links"] if l["rel"] == "next"), None)
    return out


def bewaar(naam, maak):
    pad = os.path.join(RAW, naam)
    if os.path.exists(pad) and not OPNIEUW:
        print("al aanwezig:", naam)
        return
    data = maak()
    with open(pad, "w") as fh:
        json.dump(data, fh)
    print("ok:", naam, os.path.getsize(pad), "bytes")


def natural_earth():
    tmp = tempfile.mkdtemp()
    try:
        subprocess.run(["npm", "pack", "world-atlas@2.0.2", "--silent"], cwd=tmp, check=True, stdout=subprocess.DEVNULL)
        with tarfile.open(os.path.join(tmp, "world-atlas-2.0.2.tgz")) as t:
            return json.load(t.extractfile("package/countries-10m.json"))
    finally:
        shutil.rmtree(tmp)


os.makedirs(RAW, exist_ok=True)
bewaar("provincies.json", lambda: wfs("https://service.pdok.nl/cbs/gebiedsindelingen/2023/wfs/v1_0",
                                      "gebiedsindelingen:provincie_gegeneraliseerd"))
bewaar("vaarwegen.json", lambda: wfs("https://service.pdok.nl/rws/nwbvaarwegen/wfs/v1_0", "nwbvaarwegen:vaarwegvakken"))
bewaar("landen-10m.json", natural_earth)
bewaar("kernen.json", kernen)
