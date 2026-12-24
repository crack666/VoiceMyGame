"use strict";
// Web-Oberflaeche des Spiel-Vorlesers. Bearbeitet wird der erste Bereich eines Profils.

const $ = (s) => document.querySelector(s);
const FARBEN = { text: "#2f5fd0", merkmal: "#e8710a", kante: "#0e9f9a", sprecher: "#8e44ad", ausschluss: "#c0392b" };
const merkmalFarbe = (m) => m.ausschluss ? FARBEN.ausschluss : (m.art === "kante" ? FARBEN.kante : FARBEN.merkmal);

let entwurf = neuesProfil();
let bild = null;          // Image des letzten Screenshots
let ziehen = null;        // {x0, y0, x1, y1} waehrend des Aufziehens
let letztePruefung = null;
let letzterText = "";
let galerie = [];         // Eintraege aus testdaten/<profil>/galerie.yaml
let galeriePruefung = null;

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
  pause: (e) => e.an ? "Pause" : "weiter",
  nochmal: (e) => `nochmal: „${e.text}“`,
  getippt: (e) => `${e.bereich}: Der Text wird getippt. Ab jetzt lese ich erst, wenn er stillsteht `
    + "(dauerhaft: Haken „Buchstabe für Buchstabe“ im Profil)",
  tv_weg: (e) => `Fernseher weg: ${e.grund}. Verbinde neu …`,
  tv_da: (e) => `Fernseher wieder da, nach ${e.nach_s} s`,
  leer: () => "Box ohne erkennbaren Text",
  bereich: (e) => `${e.bereich} ${e.an ? "wird wieder" : "wird nicht mehr"} vorgelesen (${e.profil})`,
  stimme: (e) => e.neu ? `Stimme ${e.name} hochgeladen (${e.sekunden} s)` : `Stimme ${e.name} gelöscht`,
  zuordnung: (e) => e.figur ? `${e.figur} spricht ${e.stimme ? "mit " + e.stimme : "wieder automatisch"} (${e.profil})`
                            : `Standardstimme ${e.stimme || "wie im Profil"} (${e.profil})`,
};

async function zustand() {
  try {
    const z = await api("/api/zustand");
    if (z.aktiv) kachel("vorlesen", `${z.aktiv.name}: ${z.status}`, z.status === "liest mit" ? "gut" : "warn");
    else kachel("vorlesen", "aus", "");
    const amGeraet = !!z.klang && z.klang.ausgabe === "geraet";
    const wo = amGeraet ? "verbunden, Ton auf anderem Gerät" : z.tv.stumm ? "verbunden, Ton aus" : "verbunden";
    const tv = z.tv.verbunden ? wo : (z.tv.fehler || "nicht verbunden");
    kachel("tv", z.spricht && !amGeraet ? tv + ", spricht" : tv, z.tv.verbunden ? "gut" : (z.tv.fehler ? "warn" : ""));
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
    zeichneBereichschalter(z.aktiv);
    zeichneSteuerung(z);
    stimmenNachVerlauf(z);
  } catch (e) {
    kachel("vorlesen", "Dienst nicht erreichbar", "warn");
  }
}

// --- Pause, letzte Ansage, Klang, Meldungen ---

let letzterZustand = null;

function zeichneSteuerung(z) {
  letzterZustand = z;
  if (!z.klang) {
    // Nach einem git pull kommt die Seite schon aus dem neuen Stand, der Dienst laeuft noch mit dem alten
    $("#banner").hidden = false;
    $("#banner").textContent = "Neue Version: Pause, Tempo und Ton gehen erst, wenn der Dienst neu gestartet ist (docker compose restart). Vorgelesen wird weiter.";
    for (const id of ["#pause", "#nochmal", "#warum", "#tempo", "#lautstaerke", "#ausgabe"]) $(id).disabled = true;
    return;
  }
  $("#vorlesen-hinweis").hidden = !!z.aktiv;
  $("#pause").disabled = !z.aktiv;
  $("#pause").textContent = z.pause ? "▶ Weiter" : "⏸ Pause";
  $("#nochmal").disabled = !z.letzte;
  $("#aus").disabled = !z.aktiv;
  zeichneLetzte(z);
  const k = z.klang;
  for (const name of ["tempo", "lautstaerke"]) {
    const regler = $("#" + name);
    if (document.activeElement !== regler) regler.value = k[name];
    $(`#${name}-wert`).textContent = Math.round(regler.value * 100) + " %";
  }
  if (document.activeElement !== $("#ausgabe")) $("#ausgabe").value = k.ausgabe;
  if (k.ausgabe === "tv") hoereZu = false;
  zeichneBanner(z);
}

function zeichneBanner(z) {
  const b = $("#banner"), k = z.klang;
  let text = "", knopf = null;
  if (z.tv.weg_seit_s !== null && !z.tv.verbunden) {
    text = `Die Verbindung zum Fernseher ist seit ${z.tv.weg_seit_s} s weg: ${z.tv.weg_grund}. `
      + (z.aktiv ? "Ich verbinde von selbst neu. Steht die Box dann noch, lese ich sie noch einmal."
                 : "Beim nächsten Vorlesen verbinde ich neu.");
  } else if (z.aktiv && !z.tv.verbunden && z.tv.fehler) {
    text = `Der Fernseher ist nicht erreichbar: ${z.tv.fehler}. Ich versuche es alle paar Sekunden wieder.`;
  } else if (k.ausgabe === "geraet" && !hoereZu) {
    text = k.hoert_jemand ? "Der Ton geht gerade an ein anderes Gerät." : "Der Fernseher ist stumm, weil der Ton an ein anderes Gerät gehen soll. Dort ist die Seite nicht offen.";
    knopf = ["Hier hören", () => tonHierher()];
  }
  if (b.dataset.stand === text) return;
  b.dataset.stand = text;
  b.hidden = !text;
  b.textContent = text;
  if (knopf) {
    const el = document.createElement("button");
    el.textContent = knopf[0];
    el.onclick = () => mitMeldung(el, knopf[1]);
    b.append(el);
  }
}

// Die letzte Ansage mit der Stimme der Figur, damit eine falsche Stimme dort zu aendern ist, wo sie auffaellt.
function zeichneLetzte(z) {
  const e = z.letzte, sel = $("#letzte-stimme");
  $("#letzte").hidden = !e;
  if (!e) return;
  const text = `Zuletzt: „${e.text}“`;
  if ($("#letzte-text").textContent !== text) $("#warum-ergebnis").hidden = true;  // es liest ja wieder
  $("#letzte-text").textContent = text;
  $("#letzte-wer").textContent = e.sprecher ? `${e.sprecher} spricht mit` : "Texte ohne Namen spricht";
  const stand = JSON.stringify([e.sprecher, e.stimme, z.stimmen]);
  if (sel.dataset.stand === stand || document.activeElement === sel) return;
  sel.dataset.stand = stand;
  sel.replaceChildren(...z.stimmen.map((s) => new Option(s, s)));
  sel.value = e.stimme || "";
  sel.onchange = () => mitMeldung(sel, async () => {
    const wahl = sel.value;
    await api("/api/zuordnung/" + z.aktiv.id, e.sprecher ? { figur: e.sprecher, stimme: wahl } : { standard: true, stimme: wahl });
    await api("/api/nochmal", {});
    melde(`${e.sprecher || "Texte ohne Namen"}: jetzt ${wahl}`);
    sel.blur();
    if ($("#stimmprofil").value === z.aktiv.id) await zuordnungLaden();
    await zustand();
  });
}

async function pauseSchalten() {
  await api("/api/pause", { an: !(letzterZustand && letzterZustand.pause) });
  await zustand();
}

async function warumStill() {
  const feld = $("#warum-ergebnis");
  feld.hidden = false;
  feld.textContent = "Ich schaue nach …";
  let r;
  try { r = await api("/api/warum", {}); } catch (e) { feld.hidden = true; throw e; }
  feld.textContent = [r.kurz, r.rat, ...(r.details.length > 1 ? r.details.map((d) => "· " + d) : [])].filter(Boolean).join("\n");
  if (!r.bild) return;
  // Das Bild gleich in den Editor, dort laesst sich das Merkmal daran neu aufziehen
  if (entwurf.id !== r.profil && !ungesichert()) { $("#profilwahl").value = r.profil; await profilWaehlen(r.profil); }
  await bildAnzeigen();
}

async function klangSetzen(daten) {
  await api("/api/klang", daten);
  await zustand();
}

// Ton auf diesem Geraet: Die Seite fragt nach neuen Ansagen und spielt sie selbst.
let hoereZu = false;
let hoerLauf = 0;
const mithoerer = new Audio();

async function tonHierher() {
  hoereZu = true;
  mithoerer.play().catch(() => {});  // im Klick anspielen, sonst sperrt der Browser spaeter den Ton
  const { nr, gilt } = await api("/api/klang", { ausgabe: "geraet" });
  hoerschleife(++hoerLauf, nr, gilt);  // ab hier: Was vorher lief, wird nicht nachgeholt
  await zustand();
}

async function hoerschleife(lauf, nr, gilt) {
  while (hoereZu && lauf === hoerLauf) {
    try {
      const r = await api(`/api/mithoeren?nr=${nr}&gilt=${gilt}`);
      if (!hoereZu || lauf !== hoerLauf) break;
      if (r.gilt && r.nr !== nr) {
        mithoerer.src = `/api/mithoeren/${r.nr}.wav`;
        mithoerer.play().catch((e) => { if (e.name === "NotAllowedError") melde("Der Browser sperrt den Ton. Einmal auf die Seite tippen."); });
      } else if (!r.gilt) mithoerer.pause();
      ({ nr, gilt } = r);
    } catch (e) { await new Promise((ok) => setTimeout(ok, 2000)); }
  }
  if (lauf === hoerLauf) mithoerer.pause();
}

async function probesatz() {
  await api("/api/probe", { text: $("#probesatz").value.trim() || "Hallo! Wollen wir zusammen weiterspielen?" });
  melde(hoereZu ? "Probesatz läuft hier" : "Probesatz läuft am Fernseher");
}

async function tvPruefen() {
  const feld = $("#tv-pruefen-ergebnis");
  feld.className = "leise";
  feld.textContent = "verbinde …";
  const r = await api("/api/tv/pruefen", {});
  feld.className = r.ok && r.eingang ? "ok" : "nein";
  feld.textContent = !r.ok ? `Klappt nicht: ${r.grund}`
    : r.eingang ? "Verbunden, die Konsole ist vorne." : "Verbunden. Jetzt am Fernseher auf den Eingang der Konsole schalten.";
  await zustand();
}

// Schalter je Bereich des aktiven Profils (#25), etwa die Antworten bei Zelda. Nur bei mehr als
// einem Bereich; neu gezeichnet nur, wenn sich etwas geaendert hat, sonst springt der Haken beim Tippen.
function zeichneBereichschalter(aktiv) {
  const box = $("#bereichschalter");
  const bereiche = aktiv && aktiv.bereiche && aktiv.bereiche.length > 1 ? aktiv.bereiche : [];
  const stand = JSON.stringify([aktiv && aktiv.id, bereiche]);
  if (box.dataset.stand === stand) return;
  box.dataset.stand = stand;
  box.innerHTML = "";
  if (!bereiche.length) return;
  const titel = document.createElement("span");
  titel.textContent = "Vorlesen:";
  box.append(titel);
  for (const b of bereiche) {
    const label = document.createElement("label");
    const haken = document.createElement("input");
    haken.type = "checkbox";
    haken.checked = b.an;
    haken.onchange = () => mitMeldung(haken, async () => {
      await api("/api/bereich", { id: aktiv.id, bereich: b.name, an: haken.checked });
      melde(`${b.name}: ${haken.checked ? "wird vorgelesen" : "wird nicht mehr vorgelesen"}`);
      await zustand();
    });
    label.append(haken, " " + b.name);
    box.append(label);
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
    b.onclick = () => mitMeldung(b, async () => { await api("/api/an", { id: p.id }); $("#warum-ergebnis").hidden = true; stimmprofilFolgt(p.id); melde(`Vorlesen mit ${p.name} an`); zustand(); });
    knoepfe.append(b);
    wahl.append(new Option(p.name, p.id));
  }
  if (!liste.length) knoepfe.textContent = "Noch kein Spiel eingerichtet.";
  $("#erste-schritte").hidden = liste.length > 0;
  wahl.append(new Option("+ Neues Profil", "neu"));
  wahl.value = waehle || (liste[0] ? liste[0].id : "neu");
  const sp = $("#stimmprofil"), vorher = sp.value;
  sp.innerHTML = "";
  for (const p of liste) sp.append(new Option(p.name, p.id));
  const aktiv = liste.find((p) => p.aktiv);
  sp.value = liste.some((p) => p.id === vorher) ? vorher : (aktiv || liste[0] || {}).id || "";
  await profilWaehlen(wahl.value);
  await stimmenLaden().catch((e) => melde(e.message));
}

// Die Stimmen zeigen immer das Spiel, das gerade laeuft; sonst aendert man sie im falschen.
function stimmprofilFolgt(id) {
  if ($("#stimmprofil").value === id) return;
  $("#stimmprofil").value = id;
  zuordnungLaden().catch((x) => melde(x.message));
}

let gesichert = "";  // Stand des Profils beim Laden oder Speichern
const standJetzt = () => JSON.stringify([$("#profilname").value.trim(), entwurf.bereiche]);
const ungesichert = () => gesichert !== "" && standJetzt() !== gesichert;

async function profilWaehlen(id) {
  entwurf = id === "neu" ? neuesProfil() : await api("/api/profile/" + id);
  if (!entwurf.bereiche.length) entwurf.bereiche = neuesProfil().bereiche;
  $("#profilname").value = entwurf.name || "";
  $("#getippt").checked = (bereich().stabil_bilder || 1) >= 2;
  $("#name-vorn").checked = !!bereich().sprecher_im_text;
  gesichert = standJetzt();
  letztePruefung = null;
  letzterText = "";
  $("#ergebnis").textContent = "";
  zeichneMerkmale();
  zeichne();
  await galerieLaden();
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
  b.merkmale.forEach((m) => rahmen(m.rechteck, merkmalFarbe(m), m.ausschluss ? "✕ " + m.name : m.name));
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
    if (w === "merkmal" || w === "kante") {
      try {
        const v = await api("/api/merkmal", { rechteck: r, aufloesung: entwurf.aufloesung, art: w });
        const n = bereich().merkmale.length + 1;
        if (w === "kante") {
          bereich().merkmale.push({ name: `Kante ${n}`, art: "kante", rechteck: r, dunkel: v.dunkel,
            faktor: v.faktor, mindestanteil: v.mindestanteil });
          melde(`Kante: ${v.dunkel} ${Math.round((1 - v.verhaeltnis) * 100)} % dunkler, jetzt ${Math.round(v.anteil_jetzt * 100)} % der Spalten`);
        } else {
          bereich().merkmale.push({ name: `Merkmal ${n}`, rechteck: r,
            farbe: v.farbe, toleranz: v.toleranz, mindestanteil: v.mindestanteil });
          melde(`Farbe übernommen, jetzt ${Math.round(v.anteil_jetzt * 100)} % im Streifen`);
        }
      } catch (e) { melde(e.message); }
      zeichneMerkmale();
    }
    zeichne();
  });
}

// Auch mit Komma („0,5“). Number() macht daraus NaN, und das kommt beim Dienst als null an.
function zahl(text) {
  const t = text.trim().replace(",", ".");
  return t !== "" && Number.isFinite(Number(t)) ? Number(t) : null;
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
      inp.onchange = () => { inp.value = setze(inp.value); zeichne(); };
      const td = document.createElement("td"); td.append(inp); return td;
    };
    const zahlfeld = (k) => feld(m[k], "", (v) => {
      const z = zahl(v);
      if (z === null) melde(`„${v}“ ist keine Zahl`); else m[k] = z;
      return m[k];
    });
    const muster = document.createElement("td");
    if (m.art === "kante") muster.textContent = `Kante, ${m.dunkel} dunkler`;
    else muster.innerHTML = `<span class="muster" style="background: rgb(${m.farbe.join(",")})"></span>`;
    const aus = document.createElement("td");
    const haken = document.createElement("input");
    haken.type = "checkbox"; haken.checked = !!m.ausschluss;
    haken.title = "Ist dieser Streifen da, wird NICHT vorgelesen (etwa eine Menüleiste)";
    haken.onchange = () => { m.ausschluss = haken.checked; letztePruefung = null; galeriePruefung = null;
                             zeichneMerkmale(); zeichne(); zeichneGalerie(); };
    aus.append(haken);
    const jetzt = document.createElement("td");
    const p = pruef && pruef.merkmale[i];
    if (p) jetzt.innerHTML = `<span class="${p.ok ? "ok" : "nein"}">${Math.round(p.anteil * 100)} %</span>`;
    const weg = document.createElement("td");
    const knopf = document.createElement("button");
    knopf.textContent = "✕"; knopf.title = "Merkmal entfernen";
    knopf.onclick = () => { bereich().merkmale.splice(i, 1); letztePruefung = null; zeichneMerkmale(); zeichne(); };
    weg.append(knopf);
    tr.append(feld(m.name, "name", (v) => (m.name = v)), muster,
              zahlfeld(m.art === "kante" ? "faktor" : "toleranz"), zahlfeld("mindestanteil"), aus, jetzt, weg);
    tbody.append(tr);
  });
}

async function screenshotHolen() {
  await api("/api/screenshot", {});
  await bildAnzeigen();
}

async function bildAnzeigen() {
  const img = new Image();
  await new Promise((ok, fehler) => { img.onload = ok; img.onerror = () => fehler(new Error("Bild lädt nicht")); img.src = "/api/screenshot.jpg?t=" + Date.now(); });
  bild = img;
  letztePruefung = null;
  letzterText = "";  // sonst spraeche "Probe vorlesen" den Text des vorigen Bildes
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
  // Bei mehreren Bereichen (Pokémon: Dialogbox und Kampftext, #35) den zeigen, dessen Box da ist
  const alle = letztePruefung.bereiche;
  const b = alle.find((x) => x.box_da) || alle[0];
  const welcher = alle.length > 1 ? `„${b.name}“: ` : "";
  letzterText = b.text;
  $("#ergebnis").textContent = (b.box_da ? `${welcher}Box erkannt: wird vorgelesen.\n`
      : `${welcher}Box NICHT erkannt, würde nicht vorgelesen: ${warumNicht(b.merkmale)}.\n`)
    + (b.sprecher ? `Name (wird nicht vorgelesen): ${b.sprecher}\n` : "")
    + `Text (${b.ocr_ms} ms): ${b.text || "(nichts erkannt)"}`;
  // Nur fuer den ersten Bereich: Nur den bearbeitet diese Seite
  if (b.geht_weiter && b === alle[0]) {
    const warnung = document.createElement("div");
    warnung.className = "nein";
    warnung.textContent = `Der Textbereich schneidet Text ab. Mit mehr Platz steht da: „${b.geht_weiter.text}“ `;
    const knopf = document.createElement("button");
    knopf.id = "bereich-groesser";
    knopf.textContent = "Bereich vergrößern";
    knopf.onclick = () => mitMeldung(knopf, async () => { bereich().text = b.geht_weiter.rechteck; zeichne(); await pruefen(); });
    warnung.append(knopf);
    $("#ergebnis").append(warnung);
  }
  zeichneMerkmale();
}

function warumNicht(merkmale) {
  return merkmale.filter((m) => !m.ok)
    .map((m) => m.ausschluss ? `Ausschluss „${m.name}“ ist da` : `„${m.name}“ fehlt`).join(", ");
}

// --- Galerie je Spiel (Issue #23) ---

function slug(name) {
  const s = name.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss");
  return s.replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "") || "profil";
}

// Ein ungespeichertes Profil bekommt beim Speichern die ID slug(Name); die Galerie heisst schon vorher so.
function galerieId() {
  if (entwurf.id !== "neu") return entwurf.id;
  const name = $("#profilname").value.trim();
  return name ? slug(name) : null;
}

async function galerieLaden() {
  const pid = galerieId();
  galerie = pid ? (await api("/api/galerie/" + pid)).eintraege : [];
  galeriePruefung = null;
  $("#galerie-ergebnis").textContent = "";
  zeichneGalerie();
}

async function galerieSpeichern(mitBox) {
  const pid = galerieId();
  if (!pid) throw new Error("Erst einen Namen für das Spiel eingeben");
  if (!bild) throw new Error("Erst einen Screenshot holen");
  const r = await api("/api/galerie/" + pid, { erwartet: mitBox ? bereich().name : null });
  galerie.push(r.eintrag);
  melde(`In der Galerie: ${mitBox ? "Box" : "keine Box"} (${galerie.length} Bilder)`);
  if (galeriePruefung) await galeriePruefen(); else zeichneGalerie();
}

async function galeriePruefen() {
  const pid = galerieId();
  if (!pid || !galerie.length) throw new Error("Die Galerie ist noch leer");
  if (!bereich().merkmale.length) throw new Error("Erst ein Merkmal aufziehen");
  if (!bereich().text) throw new Error("Erst den Textbereich aufziehen");
  galeriePruefung = await api(`/api/galerie/${pid}/pruefen`, { profil: entwurfFuerServer() });
  const falsch = galeriePruefung.bilder.filter((x) => !x.richtig);
  const menues = falsch.filter((x) => !x.erwartet).length;
  $("#galerie-ergebnis").textContent = falsch.length
    ? `${galerie.length - falsch.length} von ${galerie.length} richtig. Falsch: ${menues} Bilder ohne Box gelten als Box, `
      + `${falsch.length - menues} Boxen werden nicht erkannt. Rot umrandet; Tippen legt das Bild auf die Leinwand.`
    : `Alle ${galerie.length} Bilder richtig eingeordnet.`;
  zeichneGalerie();
}

function zeichneGalerie() {
  const box = $("#galerie");
  box.innerHTML = "";
  const pid = galerieId();
  $("#galerie-zahl").textContent = galerie.length ? `(${galerie.length} Bilder)` : "";
  if (!pid) { box.textContent = "Erst einen Namen für das Spiel eingeben."; return; }
  if (!galerie.length) { box.textContent = "Noch keine Bilder. Screenshot holen, dann „In Galerie: Box“ oder „In Galerie: keine Box“."; return; }
  const pruef = new Map(((galeriePruefung && galeriePruefung.bilder) || []).map((x) => [x.bild, x]));
  for (const e of galerie) {
    const p = pruef.get(e.bild);
    const fig = document.createElement("figure");
    if (p) fig.className = p.richtig ? "richtig" : "falsch";
    const img = document.createElement("img");
    img.loading = "lazy";
    img.src = `/api/galerie/${pid}/${e.bild}?klein=1`;
    img.alt = e.bild;
    img.title = "Auf die Leinwand legen";
    img.onclick = () => mitMeldung(img, async () => {
      await api(`/api/galerie/${pid}/${e.bild}/laden`, {});
      await bildAnzeigen();
      $("#bild").scrollIntoView({ behavior: "smooth", block: "center" });
    });
    const unter = document.createElement("figcaption");
    const art = document.createElement("button");
    art.textContent = !e.erwartet ? "keine Box" : (Array.isArray(e.erwartet) ? e.erwartet.join(" + ") : "Box");
    art.title = "Umschalten";
    art.onclick = () => mitMeldung(art, async () => {
      Object.assign(e, await api(`/api/galerie/${pid}/${e.bild}`, { erwartet: e.erwartet ? null : bereich().name }, "PUT"));
      if (galeriePruefung) await galeriePruefen(); else zeichneGalerie();
    });
    const weg = document.createElement("button");
    weg.textContent = "✕";
    weg.title = "Aus der Galerie löschen";
    weg.onclick = () => mitMeldung(weg, async () => {
      if (!confirm("Bild aus der Galerie löschen?")) return;
      await api(`/api/galerie/${pid}/${e.bild}`, undefined, "DELETE");
      galerie = galerie.filter((x) => x.bild !== e.bild);
      zeichneGalerie();
    });
    unter.append(art);
    if (p) {
      const b = p.bereiche[0];
      const urteil = document.createElement("span");
      urteil.className = p.richtig ? "ok" : "nein";
      urteil.textContent = p.richtig ? "✓" : (b && b.box_da ? "✗ gilt als Box" : "✗ nicht erkannt");
      urteil.title = b ? b.merkmale.map((m) => `${m.ausschluss ? "Ausschluss " : ""}${m.name}: ${Math.round(m.anteil * 100)} %`).join("\n") : "";
      unter.append(urteil);
    }
    unter.append(weg);
    fig.append(img, unter);
    box.append(fig);
  }
}

async function speichern() {
  const daten = entwurfFuerServer();
  if (!$("#profilname").value.trim()) throw new Error("Bitte einen Namen eingeben");
  if (!bereich().text || !bereich().merkmale.length) throw new Error("Textbereich und mindestens ein Merkmal fehlen");
  const p = await api("/api/profile/" + entwurf.id, daten, "PUT");
  melde(`Gespeichert: ${p.name}. Oben auf das Spiel tippen, dann wird vorgelesen.`);
  await profileLaden(p.id);
}

// --- Protokoll: nachsehen und nachspielen (Issue #42) ---

let ansagen = [];          // angezeigte Eintraege, die neueste zuerst

async function protokollLaden(mehr) {
  const tagwahl = $("#protokoll-tag"), profilwahl = $("#protokoll-profil");
  const frage = new URLSearchParams({ tag: tagwahl.value, profil: profilwahl.value,
    suche: $("#protokoll-suche").value.trim(), ab: mehr ? ansagen.length : 0 });
  const r = await api("/api/protokoll?" + frage);
  const tag = tagwahl.value, profil = profilwahl.value;
  tagwahl.replaceChildren(new Option("Alle Tage", ""), ...r.tage.map((t) => new Option(t.split("-").reverse().join("."), t)));
  tagwahl.value = r.tage.includes(tag) ? tag : "";
  const spiele = [...$("#profilwahl").options].filter((o) => o.value !== "neu");
  profilwahl.replaceChildren(new Option("Alle Spiele", ""), ...spiele.map((o) => new Option(o.text, o.value)));
  profilwahl.value = profil;
  ansagen = mehr ? ansagen.concat(r.ansagen) : r.ansagen;
  $("#protokoll-stand").textContent =
    `${r.treffer} ${r.treffer === 1 ? "Ansage" : "Ansagen"}. Bleibt ${r.tage_max} Tage, höchstens ${r.mb_max} MB (jetzt ${Math.round(r.mb)} MB).`;
  $("#protokoll-ergebnis").hidden = true;
  const liste = $("#protokoll");
  if (!mehr) liste.replaceChildren();
  if (!ansagen.length) liste.textContent = "Noch keine Ansagen.";
  for (const e of r.ansagen) liste.append(zeichneAnsage(e));
  $("#protokoll-mehr").hidden = ansagen.length >= r.treffer;
}

function tonHoeren(adresse) {
  if (probeAudio) probeAudio.pause();
  probeAudio = new Audio(adresse);
  return probeAudio.play();
}

async function ansageNeuLesen(e) {
  const r = await api(`/api/protokoll/${e.id}/lesen`, {});
  const zeile = document.getElementById("ansage-" + e.id).querySelector(".neu");
  zeile.className = "neu " + (r.gleich ? "ok" : "nein");
  zeile.textContent = r.gleich ? "Heute genauso gelesen" : !r.box_da ? "Heute still: keine Box erkannt" : `Heute: „${r.text}“`;
  return r;
}

async function protokollAllesLesen() {
  const feld = $("#protokoll-ergebnis");
  let anders = 0, n = 0, fehler = 0;
  feld.hidden = false;
  for (const e of [...ansagen]) {
    try { if (!(await ansageNeuLesen(e)).gleich) anders++; } catch (x) { fehler++; }
    n++;
    feld.textContent = `${n} von ${ansagen.length} neu gelesen, ${anders} anders als damals`
      + (fehler ? `, ${fehler} ohne Ergebnis` : "") + ".";
  }
}

function zeichneAnsage(e) {
  const zeile = document.createElement("article");
  zeile.id = "ansage-" + e.id;
  const wo = `/api/protokoll/${e.id}`;
  const bildlink = document.createElement("a");
  bildlink.href = wo + "/bild.jpg";
  bildlink.target = "_blank";
  const img = document.createElement("img");
  img.loading = "lazy";
  img.src = wo + "/bild.jpg?klein=1";
  img.alt = "Screenshot zu dieser Ansage";
  bildlink.append(img);
  const inhalt = document.createElement("div");
  const kopf = document.createElement("div");
  kopf.className = "leise";
  const zeit = e.zeit.slice(8, 10) + "." + e.zeit.slice(5, 7) + ". " + e.zeit.slice(11, 19);
  const spiel = [...$("#protokoll-profil").options].find((o) => o.value === e.profil);
  kopf.textContent = [zeit, spiel ? spiel.text : e.profil, e.bereich, e.stimme && "Stimme " + e.stimme,
    e.abgebrochen_nach_s !== undefined && `nach ${String(e.abgebrochen_nach_s).replace(".", ",")} s abgebrochen`]
    .filter(Boolean).join(" · ");
  const text = document.createElement("p");
  if (e.sprecher) { const b = document.createElement("b"); b.textContent = e.sprecher + ": "; text.append(b); }
  text.append(e.text);
  if (e.gesprochen) {
    const um = document.createElement("span");
    um.className = "leise umschrift";
    um.textContent = `gesprochen als „${e.gesprochen}“`;
    text.append(um);
  }
  const neu = document.createElement("div");
  neu.className = "neu";
  const knoepfe = document.createElement("div");
  knoepfe.className = "knopfreihe klein";
  const knopf = (titel, hinweis, arbeit) => {
    const b = document.createElement("button");
    b.textContent = titel;
    b.title = hinweis;
    b.onclick = () => mitMeldung(b, arbeit);
    knoepfe.append(b);
    return b;
  };
  const gehoert = knopf("▶ Gehört", "Der Ton, der damals zum Fernseher ging", () => tonHoeren(wo + "/ton.wav"));
  if (e.ton_s === undefined) { gehoert.disabled = true; gehoert.title = "Kein Ton aufgezeichnet"; }
  knopf("▶ Neu sprechen", "Denselben Text jetzt noch einmal, mit der oben gewählten Stimme", () =>
    tonHoeren(wo + "/neu.wav?" + new URLSearchParams({ stimme: $("#protokoll-stimme").value })));
  knopf("Neu lesen", "Das Bild mit dem heutigen Profil und der heutigen Texterkennung lesen", () => ansageNeuLesen(e));
  const inGalerie = (box) => async () => {
    await api(wo + "/galerie", { box });
    if (galerieId() === e.profil) await galerieLaden();
    melde(`In der Galerie: ${box ? "Box" : "keine Box"}`);
  };
  knopf("In Galerie: Box", "Bild behalten: hier soll vorgelesen werden", inGalerie(true));
  knopf("In Galerie: keine Box", "Bild behalten: hier hätte nichts vorgelesen werden sollen", inGalerie(false));
  inhalt.append(kopf, text, neu, knoepfe);
  zeile.append(bildlink, inhalt);
  return zeile;
}

// --- Stimmen je Figur (Issue #33) ---

let stimmen = [];          // [{name, herkunft, sekunden, geladen}]
let zuordnung = null;      // Antwort von /api/zuordnung/<profil>
let probeAudio = null;
let quelle = null;         // dekodierte Datei fuer den Upload
let letzterVerlauf = "";

const herkunftText = { figur: "Profil", muster: "Profil, Muster", standard: "Standard", eigen: "eigene Wahl", dienst: "Standard" };

async function stimmenLaden() {
  stimmen = (await api("/api/stimmen")).stimmen;
  zeichneStimmliste();
  await zuordnungLaden();
}

async function zuordnungLaden() {
  const pid = $("#stimmprofil").value;
  zuordnung = pid ? await api("/api/zuordnung/" + pid) : null;
  zeichneZuordnung();
}

function stimmAuswahl(wert, leerText) {
  const sel = document.createElement("select");
  sel.append(new Option(leerText, ""));
  for (const s of stimmen) sel.append(new Option(s.herkunft === "eigen" ? `${s.name} (eigene)` : s.name, s.name));
  sel.value = wert || "";
  return sel;
}

function probeHoeren(name) {
  if (probeAudio) probeAudio.pause();
  const text = $("#probesatz").value.trim();
  probeAudio = new Audio(`/api/stimmen/${encodeURIComponent(name)}/probe.wav?text=${encodeURIComponent(text)}`);
  probeAudio.onerror = () => melde("Probe ging nicht (Stimme belegt oder noch nicht geladen)");
  melde(`Probe mit ${name} wird erzeugt …`);
  probeAudio.play().catch(() => {});
}

function hoerknopf(name) {
  const b = document.createElement("button");
  b.textContent = "▶";
  b.title = `Probe mit ${name} im Browser anhören`;
  b.onclick = () => probeHoeren(name);
  return b;
}

async function zuordnen(daten) {
  zuordnung = await api("/api/zuordnung/" + $("#stimmprofil").value, daten);
  zeichneZuordnung();
}

function zeichneZuordnung() {
  const tbody = $("#figuren tbody");
  tbody.innerHTML = "";
  const std = $("#standardstimme");
  std.replaceWith(Object.assign(stimmAuswahl(zuordnung && zuordnung.standard_eigen,
    `wie im Profil (${(zuordnung && (zuordnung.standard_profil || zuordnung.standard)) || "–"})`), { id: "standardstimme" }));
  $("#standardstimme").onchange = (e) => mitMeldung(e.target, async () => {
    await zuordnen({ standard: true, stimme: e.target.value || null });
    melde(`Standardstimme: ${e.target.value || "wie im Profil"}`);
  });
  if (!zuordnung) return;
  if (!zuordnung.figuren.length) {
    const tr = document.createElement("tr");
    tr.innerHTML = `<td colspan="4" class="leise">Noch keine Figur gehört. Beim Vorlesen werden die Namen hier gesammelt.</td>`;
    tbody.append(tr);
  }
  for (const f of zuordnung.figuren) {
    const tr = document.createElement("tr");
    const name = document.createElement("td");
    name.textContent = f.name;
    if (f.zuletzt) name.title = `zuletzt ${f.zuletzt}`;
    const anzahl = document.createElement("td");
    anzahl.className = "leise";
    anzahl.textContent = f.anzahl ? `${f.anzahl}×` : "–";
    const wahl = document.createElement("td");
    const sel = stimmAuswahl(f.eigen, `automatisch: ${f.stimme} (${herkunftText[f.grund === "eigen" ? "figur" : f.grund] || f.grund})`);
    if (f.eigen) sel.querySelector("option").textContent = "automatisch (wie im Profil)";
    sel.onchange = () => mitMeldung(sel, async () => {
      await zuordnen({ figur: f.name, stimme: sel.value || null });
      melde(`${f.name}: ${sel.value || "automatisch"}`);
    });
    wahl.append(sel);
    const hoer = document.createElement("td");
    hoer.append(hoerknopf(f.stimme));
    tr.append(name, anzahl, wahl, hoer);
    tbody.append(tr);
  }
}

function zeichneStimmliste() {
  const nach = $("#protokoll-stimme"), gewaehlt = nach.value;
  nach.replaceChildren(...stimmAuswahl(gewaehlt, "wie damals").options);
  nach.value = [...nach.options].some((o) => o.value === gewaehlt) ? gewaehlt : "";
  const neuWahl = $("#neue-figur-stimme"), vorher = neuWahl.value;
  neuWahl.innerHTML = "";
  for (const s of stimmen) neuWahl.append(new Option(s.herkunft === "eigen" ? `${s.name} (eigene)` : s.name, s.name));
  if (stimmen.some((s) => s.name === vorher)) neuWahl.value = vorher;
  const box = $("#stimmliste");
  box.innerHTML = "";
  for (const s of stimmen) {
    const el = document.createElement("span");
    el.className = "stimme " + s.herkunft;
    const text = document.createElement("span");
    text.textContent = s.name;
    const info = document.createElement("span");
    info.className = "leise";
    info.textContent = `${s.herkunft === "eigen" ? "eigene" : "Grundstimme"}${s.sekunden ? ", " + String(s.sekunden).replace(".", ",") + " s" : ""}${s.geladen ? "" : ", nicht geladen"}`;
    el.append(text, info, hoerknopf(s.name));
    if (s.herkunft === "eigen") {
      const weg = document.createElement("button");
      weg.textContent = "✕";
      weg.title = "Eigene Stimme löschen";
      weg.onclick = () => mitMeldung(weg, async () => {
        if (!confirm(`Stimme ${s.name} löschen? Figuren mit dieser Stimme sprechen dann wieder automatisch.`)) return;
        await api("/api/stimmen/" + encodeURIComponent(s.name), undefined, "DELETE");
        melde(`Stimme ${s.name} gelöscht`);
        await stimmenLaden();
      });
      el.append(weg);
    }
    box.append(el);
  }
}

// Neue Figuren erscheinen, sobald sie vorgelesen werden; nicht neu zeichnen, solange eine Auswahl offen ist.
function stimmenNachVerlauf(z) {
  const neu = z.verlauf.find((e) => e.art === "vorgelesen" && e.sprecher);
  const stand = neu ? neu.zeit + neu.sprecher : "";
  if (stand === letzterVerlauf || !zuordnung || !z.aktiv || z.aktiv.id !== zuordnung.id) return;
  if (document.activeElement && document.activeElement.closest("#stimmen-teil select")) return;
  letzterVerlauf = stand;
  zuordnungLaden().catch(() => {});
}

// Upload: Der Browser dekodiert jedes Format, das er abspielen kann, schneidet ab/bis aus und
// schickt WAV 24 kHz mono 16 bit. So braucht der Dienst weder ffmpeg noch soundfile.
const RATE = 24000;

async function dateiDekodieren(datei) {
  const ctx = new AudioContext();
  try { return await ctx.decodeAudioData(await datei.arrayBuffer()); }
  catch (e) { throw new Error("Diese Datei kann der Browser nicht lesen"); }
  finally { ctx.close(); }
}

async function ausschnittAlsWav() {
  if (!quelle) throw new Error("Erst eine Datei wählen");
  const ab = Math.max(0, Number($("#stimm-ab").value) || 0);
  const bis = Math.min(quelle.duration, Number($("#stimm-bis").value) || quelle.duration);
  const dauer = Math.min(30, bis - ab);
  if (!(dauer >= 2)) throw new Error("Der Ausschnitt muss mindestens 2 s lang sein");
  const off = new OfflineAudioContext(1, Math.ceil(dauer * RATE), RATE);
  const src = off.createBufferSource();
  src.buffer = quelle;
  src.connect(off.destination);
  src.start(0, ab, dauer);
  const daten = (await off.startRendering()).getChannelData(0);
  let spitze = 0;
  for (const x of daten) spitze = Math.max(spitze, Math.abs(x));
  const faktor = spitze > 0 ? 0.9 / spitze : 1;  // auf einheitliche Lautstaerke
  const n = daten.length, puffer = new ArrayBuffer(44 + n * 2), v = new DataView(puffer);
  const schreib = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  schreib(0, "RIFF"); v.setUint32(4, 36 + n * 2, true); schreib(8, "WAVE"); schreib(12, "fmt ");
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, RATE, true);
  v.setUint32(28, RATE * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  schreib(36, "data"); v.setUint32(40, n * 2, true);
  for (let i = 0; i < n; i++) v.setInt16(44 + i * 2, Math.max(-1, Math.min(1, daten[i] * faktor)) * 32767, true);
  return { wav: new Blob([puffer], { type: "audio/wav" }), dauer };
}

function dauerHinweis(dauer) {
  const d = dauer.toFixed(1).replace(".", ",");
  if (dauer < 5) return `Ausschnitt ${d} s: unter 5 s wird die Stimme ungenauer.`;
  if (dauer > 15) return `Ausschnitt ${d} s: über 15 s wird es nicht besser, nur das Einlesen dauert länger.`;
  return `Ausschnitt ${d} s: passt.`;
}

async function stimmdateiGewaehlt() {
  const datei = $("#stimmdatei").files[0];
  quelle = null;
  if (!datei) return;
  $("#stimm-info").textContent = "Datei wird gelesen …";
  quelle = await dateiDekodieren(datei);
  if (!$("#stimmname").value.trim()) $("#stimmname").value = slug(datei.name.replace(/\.[^.]+$/, "")).slice(0, 32);
  $("#stimm-ab").value = 0;
  $("#stimm-bis").value = Math.min(quelle.duration, 15).toFixed(1);
  $("#stimm-info").textContent = `Datei: ${quelle.duration.toFixed(1).replace(".", ",")} s. `
    + "Mit ab/bis ein Stück wählen, in dem nur diese Stimme spricht, und es anhören. "
    + dauerHinweis(Math.min(quelle.duration, 15));
}

async function ausschnittAnhoeren() {
  const { wav, dauer } = await ausschnittAlsWav();
  if (probeAudio) probeAudio.pause();
  probeAudio = new Audio(URL.createObjectURL(wav));
  probeAudio.play().catch(() => {});
  $("#stimm-info").textContent = dauerHinweis(dauer);
}

async function stimmeHochladen() {
  const name = slug($("#stimmname").value.trim()).slice(0, 32);
  if (!$("#stimmname").value.trim()) throw new Error("Bitte einen Namen für die Stimme eingeben");
  const { wav, dauer } = await ausschnittAlsWav();
  $("#stimm-info").textContent = `Wird hochgeladen und eingelesen (${dauer.toFixed(1).replace(".", ",")} s) …`;
  const r = await fetch("/api/stimmen/" + encodeURIComponent(name), { method: "POST", headers: { "Content-Type": "audio/wav" }, body: wav });
  const inhalt = await r.json().catch(() => ({}));
  if (!r.ok) { $("#stimm-info").textContent = ""; throw new Error(inhalt.detail || r.statusText); }
  $("#stimm-info").textContent = `Stimme ${name} ist bereit. Jetzt oben einer Figur zuordnen.`;
  melde(`Stimme ${name} bereit`);
  await stimmenLaden();
}

async function figurHinzufuegen() {
  const name = $("#neue-figur").value.trim();
  if (!name) throw new Error("Bitte den Namen der Figur eingeben, so wie er im Spiel steht");
  const stimme = $("#neue-figur-stimme").value;
  if (!stimme) throw new Error("Keine Stimme geladen");
  await zuordnen({ figur: name, stimme });
  $("#neue-figur").value = "";
  melde(`${name} spricht mit ${stimme}`);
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
  $("#galerie-box").onclick = (e) => mitMeldung(e.target, () => galerieSpeichern(true));
  $("#galerie-keine").onclick = (e) => mitMeldung(e.target, () => galerieSpeichern(false));
  $("#galerie-pruefen").onclick = (e) => mitMeldung(e.target, galeriePruefen);
  $("#getippt").onchange = (e) => { bereich().stabil_bilder = e.target.checked ? 2 : 1; };
  $("#name-vorn").onchange = (e) => { bereich().sprecher_im_text = e.target.checked; };
  $("#profilname").onchange = () => { if (entwurf.id === "neu") galerieLaden().catch((x) => melde(x.message)); };
  $("#aus").onclick = (e) => mitMeldung(e.target, async () => { await api("/api/aus", {}); zustand(); });
  $("#still").onclick = (e) => mitMeldung(e.target, () => api("/api/still", {}));
  $("#profilwahl").onchange = (e) => {
    if (ungesichert() && !confirm("Die Änderungen an diesem Spiel sind nicht gespeichert. Verwerfen?")) {
      e.target.value = entwurf.id;
      return;
    }
    profilWaehlen(e.target.value).catch((x) => melde(x.message));
  };
  window.addEventListener("beforeunload", (e) => { if (ungesichert()) e.preventDefault(); });
  $("#pause").onclick = (e) => mitMeldung(e.target, pauseSchalten);
  $("#nochmal").onclick = (e) => mitMeldung(e.target, () => api("/api/nochmal", {}));
  $("#warum").onclick = (e) => mitMeldung(e.target, warumStill);
  for (const name of ["tempo", "lautstaerke"]) {
    $("#" + name).oninput = (e) => { $(`#${name}-wert`).textContent = Math.round(e.target.value * 100) + " %"; };
    $("#" + name).onchange = (e) => mitMeldung(e.target, async () => {
      e.target.blur();
      await klangSetzen({ [name]: Number(e.target.value) });
      melde("Gilt ab dem nächsten Satz");
    });
  }
  $("#ausgabe").onchange = (e) => mitMeldung(e.target, async () => {
    e.target.blur();
    if (e.target.value === "geraet") return tonHierher();
    hoereZu = false;
    mithoerer.pause();
    await klangSetzen({ ausgabe: "tv" });
  });
  $("#klang-probe").onclick = (e) => mitMeldung(e.target, probesatz);
  $("#schritt-probe").onclick = (e) => mitMeldung(e.target, probesatz);
  $("#tv-pruefen").onclick = (e) => mitMeldung(e.target, tvPruefen);
  $("#schritt-spiel").onclick = (e) => mitMeldung(e.target, async () => {
    await screenshotHolen();
    $("#profilname").focus();
    $("#profilname").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  $("#stimmprofil").onchange = () => zuordnungLaden().catch((x) => melde(x.message));
  $("#figur-dazu").onclick = (e) => mitMeldung(e.target, figurHinzufuegen);
  $("#stimmdatei").onchange = () => stimmdateiGewaehlt().catch((x) => { $("#stimm-info").textContent = ""; melde(x.message); });
  $("#stimm-anhoeren").onclick = (e) => mitMeldung(e.target, ausschnittAnhoeren);
  $("#stimm-hochladen").onclick = (e) => mitMeldung(e.target, stimmeHochladen);
  const neuLaden = () => protokollLaden().catch((x) => melde(x.message));
  $("#protokoll-tag").onchange = neuLaden;
  $("#protokoll-profil").onchange = neuLaden;
  $("#protokoll-suche").onchange = neuLaden;
  $("#protokoll-aktualisieren").onclick = (e) => mitMeldung(e.target, () => protokollLaden());
  $("#protokoll-mehr").onclick = (e) => mitMeldung(e.target, () => protokollLaden(true));
  $("#protokoll-lesen").onclick = (e) => mitMeldung(e.target, protokollAllesLesen);
  document.querySelectorAll("input[name=werkzeug]").forEach((r) => (r.onchange = zeichne));
  try { await profileLaden(); } catch (e) { melde(e.message); }
  neuLaden();
  zeichne();
  zustand();
  setInterval(zustand, 2000);
});
