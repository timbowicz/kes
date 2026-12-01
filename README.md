# Kes leert

Oefenspellen voor het huiswerk en de toetsen van Kes. Live op https://kes.timkoppers.com
(GitHub Pages, statisch, geen build-stap voor de site zelf).

## Structuur
- `index.html` + `lessen.js`: overzicht van alle lessen. Een les toevoegen = één regel in `lessen.js`.
- `shared/`: gedeelde stijl (`kes.css`), topografie-engine (`topo.js`), spelerskeuze (`speler.js`), audio, icoon.
- `topografie-<provincie>/`: één les per map, altijd dezelfde bestanden:
  - `data.js`: inhoud (namen, spelling, tips, feitjes). Dit schrijf je zelf, met het werkblad erbij.
  - `kaart.json`: wat er op de kaart moet (uitsnede, kanalen, eilanden, wateren). Klein en met de hand.
  - `map.js`: de kaart zelf. **Gegenereerd** door `tools/kaart.py`, niet met de hand aanpassen.
  - `index.html`, `manifest.webmanifest`: gegenereerd door `tools/nieuwe_les.py`, verder hetzelfde voor elke les.
  - `audio/` (optioneel): `naam-<id>.mp3` en `item-<id>.mp3`. Ontbreekt het, dan praat de browserstem.
- `tools/`: scripts om lessen te maken (zie hieronder). `tools/raw/` = ruwe kaartdata, niet in git.

De engine kent vijf soorten plekken (`type` in data.js): `plaats` (stip), `kanaal` (lijn), `water` (vlak:
zee, meer, baai), `eiland` en `rug` (brede strook, zoals de Hondsrug). Elke provincie past daarin.

## Nieuwe topografie-les (bijv. Friesland)
Nodig: een foto van het werkblad (kaart + namenlijst). Eenmalig: `pip install shapely` en
`python3 tools/bronnen.py` (haalt provinciegrenzen, alle vaarwegen, bevolkingskernen en buurlanden op).

1. `python3 tools/nieuwe_les.py friesland`
   Maakt de map met pagina, sjablonen en een kaart.json met een uitsnede rond de provincie, en zet de les in `lessen.js`.
2. **data.js** vullen: elk nummer/letter van het werkblad een item, in de volgorde van het werkblad.
   Uitleg van alle velden staat bovenin het bestand. Spelling van het werkblad aanhouden.
3. **kaart.json** aanvullen (uitleg bovenin `tools/kaart.py`):
   - `plaatsen`: niets doen. `kaart.py` zoekt ze op (CBS-bevolkingskernen, anders PDOK) en schrijft ze terug.
     Niet gevonden (bijv. een wijk zoals Hoogkerk)? Dan `[lon, lat]` met de hand.
   - `kanalen`: `{"a": ["Van Harinxmakanaal"]}`, de naam zoals in NWB Vaarwegen. Meerdere namen = één lijn.
   - `eilanden`: `{"ameland": [lon0, lat0, lon1, lat1]}`, een vak om het eiland heen.
   - `wateren`: `{"meer": [lon, lat]}` voor los water binnen het land, of `{"vlak": [[lon, lat], ...]}`,
     een grove vorm die met het land wordt bijgesneden (zie Waddenzee/Eems/Dollard in Groningen).
   - `ruggen`, `tags`, `labels`, `beeld`: alleen als het automatische niet mooi is.
4. `python3 tools/kaart.py friesland`: bouwt `map.js` en zegt precies wat er nog ontbreekt.
5. `node tools/check.js`: controleert alle lessen (ids, nummers, spelling vs. haken, foute spellingen, kaart).
6. In `lessen.js` het `aantal` en de korte `tekst` invullen.
7. `python3 tools/versie.py`: cache-versie omhoog (anders houden iPads de oude versie vast).
8. Testen in de browser (Playwright met `file://` werkt), dan committen.

Voorbeelden om van af te kijken: `topografie-groningen/` (zee, eilanden, wateren) en `topografie-drenthe/` (zandrug).

## Na een wijziging aan de site
`python3 tools/versie.py` (versienummer achter alle css/js-links).

Voortgang staat in `localStorage` op het apparaat zelf. Geen accounts, geen tracking.
De `id` van een item niet meer veranderen als er al mee geoefend is: de voortgang hangt eraan.

Kaartdata: © CBS/PDOK (CC-BY), RWS/PDOK NWB Vaarwegen (CC0), CBS-bevolkingskernen (CC-BY),
Natural Earth (publiek domein).
