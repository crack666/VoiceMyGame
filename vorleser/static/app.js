"use strict";
// Web-Oberflaeche des Spiel-Vorlesers. Bearbeitet wird der erste Bereich eines Profils.

const $ = (s) => document.querySelector(s);
const FARBEN = { text: "#2f5fd0", merkmal: "#e8710a", sprecher: "#8e44ad" };

let entwurf = neuesProfil();
let bild = null;          // Image des letzten Screenshots
let ziehen = null;        // {x0, y0, x1, y1} waehrend des Aufziehens
let letztePruefung = null;
let letzterText = "";

function neuesProfil() {
  return { id: "neu", name: "", aufloesung: [1920, 1080],
           bereiche: [{ name: "Dialogbox", text: null, merkmale: [], sprecher: null }] };
}
const bereich = () => entwurf.bereiche[0];

async function api(pfad, daten, methode) {
  const r = await fetch(pfad, {
    method: methode || (daten === undefined ? "GET" : "POST"),
    headers: daten === undefined ? {} : { "Content-Type": "application/json" },
    body: daten === undefined ? undefined : JSON.stringify(daten),
  });
  const typ = r.headers.get("content-type") || "";
  const inhalt = typ.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error((inhalt && inhalt.detail) || r.statusText);
  return inhalt;
}

function melde(text) {
  const m = $("#meldung");
  m.textContent = text;
  m.classList.add("zeigen");
  clearTimeout(melde.t);
  melde.t = setTimeout(() => m.classList.remove("zeigen"), 3500);
}

async function mitMeldung(knopf, arbeit) {
  knopf.disabled = true;
  try { await arbeit(); } catch (e) { melde(e.message); } finally { knopf.disabled = false; }
}

// --- Zustand und Verlauf ---

function kachel(id, text, art) {
  $("#z-" + id).textContent = text;
  $("#k-" + id).className = "kachel " + (art || "");
}

const VERLAUF_TEXT = {
  vorgelesen: (e) => `${e.sprecher ? e.sprecher + ": " : "vorgelesen: "}„${e.text}“ (${e.stimme ? "Stimme " + e.stimme + ", " : ""}Erkennung ${e.ocr_ms} ms)`,
  abgebrochen: (e) => `abgebrochen (${e.grund})`,
  probe: (e) => `Probe: „${e.text}“`,
  an: (e) => `Vorlesen an: ${e.profil}`,
  aus: (e) => `Vorlesen aus (${e.profil})`,
  pausiert: (e) => `pausiert: ${e.grund}`,
  leer: () => "Box ohne erkennbaren Text",
};

async function zustand() {
  try {
    const z = await api("/api/zustand");
    if (z.aktiv) kachel("vorlesen", `${z.aktiv.name}: ${z.status}`, z.status === "liest mit" ? "gut" : "warn");
    else kachel("vorlesen", "aus", "");
    const tv = z.tv.verbunden ? (z.tv.stumm ? "verbunden, Ton aus" : "verbunden") : (z.tv.fehler || "nicht verbunden");
    kachel("tv", z.spricht ? tv + ", spricht" : tv, z.tv.verbunden ? "gut" : (z.tv.fehler ? "warn" : ""));
    const f = z.modelle.fehler || {};
    const teile = [z.modelle.ocr ? "Erkennung bereit" : (f.ocr ? "Erkennung kaputt" : "Erkennung lädt"),
                   z.modelle.stimme ? "Stimme bereit" : (f.stimme ? "Stimme kaputt" : "Stimme lädt")];
    kachel("modelle", teile.join(", "), z.modelle.ocr && z.modelle.stimme ? "gut" : (f.ocr || f.stimme ? "warn" : ""));
    const liste = $("#verlauf");
    liste.innerHTML = "";
    for (const e of z.verlauf) {
      const li = document.createElement("li");
      const zeit = document.createElement("span");
      zeit.className = "zeit";
      zeit.textContent = e.zeit;
      li.append(zeit, (VERLAUF_TEXT[e.art] || ((x) => x.art))(e));
      liste.append(li);
    }
    document.querySelectorAll("#profilknoepfe button").forEach((b) =>
      b.classList.toggle("aktiv", !!z.aktiv && z.aktiv.id === b.dataset.id));
  } catch (e) {
    kachel("vorlesen", "Dienst nicht erreichbar", "warn");
  }
}

// --- Profile ---

async function profileLaden(waehle) {
  const liste = await api("/api/profile");
  const knoepfe = $("#profilknoepfe");
  knoepfe.innerHTML = "";
  const wahl = $("#profilwahl");
  wahl.innerHTML = "";
  for (const p of liste) {
    const b = document.createElement("button");
    b.textContent = p.name;
    b.dataset.id = p.id;
    b.classList.toggle("aktiv", p.aktiv);
    b.onclick = () => mitMeldung(b, async () => { await api("/api/an", { id: p.id }); melde(`Vorlesen mit ${p.name} an`); zustand(); });
    knoepfe.append(b);
    wahl.append(new Option(p.name, p.id));
  }
  if (!liste.length) knoepfe.textContent = "Noch kein Profil gespeichert.";
  wahl.append(new Option("+ Neues Profil", "neu"));
  wahl.value = waehle || (liste[0] ? liste[0].id : "neu");
  await profilWaehlen(wahl.value);
}

async function profilWaehlen(id) {
  entwurf = id === "neu" ? neuesProfil() : await api("/api/profile/" + id);
  if (!entwurf.bereiche.length) entwurf.bereiche = neuesProfil().bereiche;
  $("#profilname").value = entwurf.name || "";
  letztePruefung = null;
  $("#ergebnis").textContent = "";
  zeichneMerkmale();
  zeichne();
}

// --- Leinwand ---

function zeichne() {
  const c = $("#bild");
  const g = c.getContext("2d");
  g.clearRect(0, 0, c.width, c.height);
  if (bild) g.drawImage(bild, 0, 0, c.width, c.height);
  $("#leer").style.display = bild ? "none" : "flex";
  const sx = c.width / entwurf.aufloesung[0], sy = c.height / entwurf.aufloesung[1];
  const rahmen = (r, farbe, titel) => {
    if (!r) return;
    g.lineWidth = 4; g.strokeStyle = farbe;
    g.strokeRect(r[0] * sx, r[1] * sy, r[2] * sx, r[3] * sy);
    g.font = "bold 26px system-ui"; g.fillStyle = farbe;
    g.fillText(titel, r[0] * sx + 4, Math.max(26, r[1] * sy - 6));
  };
  const b = bereich();
  rahmen(b.text, FARBEN.text, "Text");
  rahmen(b.sprecher, FARBEN.sprecher, "Name");
  b.merkmale.forEach((m) => rahmen(m.rechteck, FARBEN.merkmal, m.name));
  if (ziehen) {
    const w = $("input[name=werkzeug]:checked").value;
    g.setLineDash([12, 8]);
    rahmen(normiert(ziehen), FARBEN[w], "");
    g.setLineDash([]);
  }
}

function punkt(ev) {
  const c = $("#bild"), r = c.getBoundingClientRect();
  return [(ev.clientX - r.left) / r.width * entwurf.aufloesung[0], (ev.clientY - r.top) / r.height * entwurf.aufloesung[1]];
}

function normiert(z) {
  const x = Math.round(Math.min(z.x0, z.x1)), y = Math.round(Math.min(z.y0, z.y1));
  return [x, y, Math.round(Math.abs(z.x1 - z.x0)), Math.round(Math.abs(z.y1 - z.y0))];
}

function leinwandEinrichten() {
  const c = $("#bild");
  c.addEventListener("pointerdown", (ev) => {
    if (!bild) return;
    c.setPointerCapture(ev.pointerId);
    const [x, y] = punkt(ev);
    ziehen = { x0: x, y0: y, x1: x, y1: y };
  });
  c.addEventListener("pointermove", (ev) => {
    if (!ziehen) return;
    [ziehen.x1, ziehen.y1] = punkt(ev);
    zeichne();
  });
  c.addEventListener("pointerup", async () => {
    if (!ziehen) return;
    const r = normiert(ziehen);
    ziehen = null;
    if (r[2] < 3 || r[3] < 2) { zeichne(); return; }
    const w = $("input[name=werkzeug]:checked").value;
    if (w === "text") bereich().text = r;
    if (w === "sprecher") bereich().sprecher = r;
    if (w === "merkmal") {
      try {
        const v = await api("/api/merkmal", { rechteck: r, aufloesung: entwurf.aufloesung });
        bereich().merkmale.push({ name: `Merkmal ${bereich().merkmale.length + 1}`, rechteck: r,
          farbe: v.farbe, toleranz: v.toleranz, mindestanteil: v.mindestanteil });
        melde(`Farbe übernommen, jetzt ${Math.round(v.anteil_jetzt * 100)} % im Streifen`);
      } catch (e) { melde(e.message); }
      zeichneMerkmale();
    }
    zeichne();
  });
}

function zeichneMerkmale() {
  const tbody = $("#merkmale tbody");
  tbody.innerHTML = "";
  const pruef = letztePruefung && letztePruefung.bereiche[0];
  bereich().merkmale.forEach((m, i) => {
    const tr = document.createElement("tr");
    const feld = (wert, klasse, setze) => {
      const inp = document.createElement("input");
      inp.value = wert; if (klasse) inp.className = klasse;
      inp.onchange = () => { setze(inp.value); zeichne(); };
      const td = document.createElement("td"); td.append(inp); return td;
    };
    const muster = document.createElement("td");
    muster.innerHTML = `<span class="muster" style="background: rgb(${m.farbe.join(",")})"></span>`;
    const jetzt = document.createElement("td");
    const p = pruef && pruef.merkmale[i];
    if (p) jetzt.innerHTML = `<span class="${p.ok ? "ok" : "nein"}">${Math.round(p.anteil * 100)} %</span>`;
    const weg = document.createElement("td");
    const knopf = document.createElement("button");
    knopf.textContent = "✕"; knopf.title = "Merkmal entfernen";
    knopf.onclick = () => { bereich().merkmale.splice(i, 1); letztePruefung = null; zeichneMerkmale(); zeichne(); };
    weg.append(knopf);
    tr.append(feld(m.name, "name", (v) => (m.name = v)), muster,
              feld(m.toleranz, "", (v) => (m.toleranz = Number(v))),
              feld(m.mindestanteil, "", (v) => (m.mindestanteil = Number(v))), jetzt, weg);
    tbody.append(tr);
  });
}

async function screenshotHolen() {
  await api("/api/screenshot", {});
  const img = new Image();
  await new Promise((ok, fehler) => { img.onload = ok; img.onerror = () => fehler(new Error("Bild lädt nicht")); img.src = "/api/screenshot.jpg?t=" + Date.now(); });
  bild = img;
  letztePruefung = null;
  zeichneMerkmale();
  zeichne();
}

function entwurfFuerServer() {
  entwurf.name = $("#profilname").value.trim();
  // stimmen gibt es in der Oberflaeche (noch) nicht zu bearbeiten, sie muessen beim Speichern erhalten bleiben.
  return { name: entwurf.name || "Entwurf", aufloesung: entwurf.aufloesung, bereiche: entwurf.bereiche,
           stimmen: entwurf.stimmen };
}

async function pruefen() {
  if (!bereich().text) throw new Error("Erst den Textbereich aufziehen");
  if (!bereich().merkmale.length) throw new Error("Erst ein Merkmal aufziehen");
  letztePruefung = await api("/api/pruefen", { profil: entwurfFuerServer() });
  const b = letztePruefung.bereiche[0];
  letzterText = b.text;
  $("#ergebnis").textContent = (b.box_da ? "Box erkannt: wird vorgelesen.\n" : "Box NICHT erkannt: Merkmale passen nicht, würde nicht vorgelesen.\n")
    + `Text (${b.ocr_ms} ms): ${b.text || "(nichts erkannt)"}`;
  zeichneMerkmale();
}

async function speichern() {
  const daten = entwurfFuerServer();
  if (!$("#profilname").value.trim()) throw new Error("Bitte einen Namen eingeben");
  if (!bereich().text || !bereich().merkmale.length) throw new Error("Textbereich und mindestens ein Merkmal fehlen");
  const p = await api("/api/profile/" + entwurf.id, daten, "PUT");
  melde(`Gespeichert: ${p.name}`);
  await profileLaden(p.id);
}

document.addEventListener("DOMContentLoaded", async () => {
  leinwandEinrichten();
  $("#screenshot").onclick = (e) => mitMeldung(e.target, screenshotHolen);
  $("#pruefen").onclick = (e) => mitMeldung(e.target, pruefen);
  $("#probe").onclick = (e) => mitMeldung(e.target, async () => {
    if (!letzterText) await pruefen();
    if (!letzterText) throw new Error("Kein Text erkannt");
    await api("/api/probe", { text: letzterText });
    melde("Probe läuft am Fernseher");
  });
  $("#speichern").onclick = (e) => mitMeldung(e.target, speichern);
  $("#aus").onclick = (e) => mitMeldung(e.target, async () => { await api("/api/aus", {}); zustand(); });
  $("#still").onclick = (e) => mitMeldung(e.target, () => api("/api/still", {}));
  $("#profilwahl").onchange = (e) => profilWaehlen(e.target.value).catch((x) => melde(x.message));
  document.querySelectorAll("input[name=werkzeug]").forEach((r) => (r.onchange = zeichne));
  try { await profileLaden(); } catch (e) { melde(e.message); }
  zeichne();
  zustand();
  setInterval(zustand, 2000);
});
