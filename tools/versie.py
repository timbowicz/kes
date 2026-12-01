"""Zet het versienummer achter alle css/js-links op nu, anders houden iPads de oude versie vast.

  python3 tools/versie.py
"""
import datetime, glob, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
v = datetime.datetime.now().strftime("%Y%m%d%H%M")
for pad in [os.path.join(ROOT, "index.html")] + glob.glob(os.path.join(ROOT, "*", "index.html")):
    txt = open(pad).read()
    nieuw = re.sub(r'((?:href|src)="[^"]*\.(?:css|js))(?:\?v=\d+)?"', rf'\1?v={v}"', txt)
    if nieuw != txt:
        open(pad, "w").write(nieuw)
        print("v=" + v, os.path.relpath(pad, ROOT))
