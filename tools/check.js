// Controleert alle lessen uit lessen.js: inhoud (data.js) tegen kaart (map.js) en de pagina.
//   node tools/check.js
// Fouten = moet eerst opgelost. Let op = even nakijken.
"use strict";
const fs = require("fs"), path = require("path"), vm = require("vm");
const ROOT = path.join(__dirname, "..");
const SOORTEN = { plaats: "points", kanaal: "canals", eiland: "islands", water: "waters", rug: "ridges" };

function laad(...files) {
  const ctx = { window: {} };
  vm.createContext(ctx);
  files.forEach((f) => vm.runInContext(fs.readFileSync(f, "utf8"), ctx, { filename: f }));
  return ctx.window;
}

let fouten = 0, letop = 0;
const fout = (les, m) => { fouten++; console.log(`FOUT    ${les}: ${m}`); };
const let_op = (les, m) => { letop++; console.log(`let op  ${les}: ${m}`); };

const { LESSEN } = laad(path.join(ROOT, "lessen.js"));
const ids = new Set();
for (const l of LESSEN) {
  if (ids.has(l.id)) fout(l.id, "staat twee keer in lessen.js");
  ids.add(l.id);
  const dir = path.join(ROOT, l.id);
  const need = ["index.html", "data.js"].concat(l.id.startsWith("topografie-") ? ["map.js", "kaart.json", "manifest.webmanifest"] : []);
  const missing = need.filter((f) => !fs.existsSync(path.join(dir, f)));
  if (missing.length) { fout(l.id, "bestanden ontbreken: " + missing.join(", ")); continue; }
  if (!l.id.startsWith("topografie-")) continue;

  let W;
  try { W = laad(path.join(dir, "map.js"), path.join(dir, "data.js")); } catch (e) { fout(l.id, "JavaScript-fout: " + e.message); continue; }
  const L = W.LESSON, M = W.MAP;
  if (!L || !M) { fout(l.id, "window.LESSON of window.MAP ontbreekt"); continue; }
  if (L.id !== l.id) fout(l.id, `id in data.js is ${L.id}`);
  if (L.items.length !== l.aantal) fout(l.id, `lessen.js zegt aantal ${l.aantal}, data.js heeft ${L.items.length} items`);
  if (/\.\.\./.test(l.tekst)) fout(l.id, "tekst in lessen.js is nog niet ingevuld");

  const seenId = new Set(), seenNr = new Set(), seenName = new Map();
  for (const it of L.items) {
    const tag = `${it.nr || "?"} ${it.name || it.id}`;
    const soort = it.type || "plaats";
    if (seenId.has(it.id)) fout(l.id, `${tag}: id dubbel`); seenId.add(it.id);
    if (seenNr.has(it.nr)) fout(l.id, `${tag}: nummer dubbel`); seenNr.add(it.nr);
    for (const k of ["id", "nr", "name", "spel", "tip", "feit"]) if (!it[k]) fout(l.id, `${tag}: ${k} ontbreekt`);
    if (!SOORTEN[soort]) { fout(l.id, `${tag}: onbekend type ${soort}`); continue; }
    if (!(M[SOORTEN[soort]] || {})[it.id]) fout(l.id, `${tag}: geen ${soort} met id "${it.id}" in map.js (draai tools/kaart.py)`);
    if (it.spel && it.spel.replace(/[\[\]]/g, "") !== it.name) fout(l.id, `${tag}: spel zonder haken is "${it.spel.replace(/[\[\]]/g, "")}", niet de naam`);
    if (!Array.isArray(it.fout) || it.fout.length < 3) fout(l.id, `${tag}: minstens 3 foute spellingen nodig (spellingspeurder)`);
    else it.fout.forEach((f) => {
      if (f === it.name || (it.ook || []).includes(f)) fout(l.id, `${tag}: "${f}" staat bij fout maar is goed`);
    });
    const n = it.name.toLowerCase();
    if (seenName.has(n)) fout(l.id, `${tag}: naam dubbel`); seenName.set(n, it);
    if (it.feit && it.feit.length > 220) let_op(l.id, `${tag}: feitje is lang (${it.feit.length} tekens)`);
    if (it.size && !["hoofdstad", "stad"].includes(it.size)) fout(l.id, `${tag}: size "${it.size}" onbekend`);
  }
  const html = fs.readFileSync(path.join(dir, "index.html"), "utf8");
  for (const f of ["map.js", "data.js", "../shared/topo.js", "../shared/speler.js"]) if (!html.includes(`src="${f}`)) fout(l.id, `index.html laadt ${f} niet`);
  if (!html.includes(`<title>${L.title}</title>`)) let_op(l.id, "titel in index.html klopt niet met data.js");
  if (!fs.existsSync(path.join(dir, "audio"))) let_op(l.id, "geen audio-map: de app gebruikt de browserstem");
  console.log(`ok      ${l.id}: ${L.items.length} items`);
}
console.log(fouten ? `\n${fouten} fout(en), ${letop}x let op` : `\nAlles in orde (${letop}x let op)`);
process.exit(fouten ? 1 : 0);
