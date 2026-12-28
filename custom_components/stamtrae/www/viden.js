// Stamtræ: alt det programmet kan regne ud af træet – slægtskab, livsforløb, livshistorier, fejltjek, mærkedage og statistik.
// Ingen skærm og ingen server her, så det kan testes for sig selv (node).
(function (rod) {
"use strict";
const MDR = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober", "november", "december"];

// Danmarkshistorien, vist ved siden af et livsforløb. [år, måned, dag, tekst]
const DANMARK = [
  [1788, 6, 20, "Stavnsbåndet ophæves"], [1801, 4, 2, "Slaget på Reden"], [1807, 9, 2, "København bombarderes af englænderne"], [1813, 1, 5, "Statsbankerotten"],
  [1814, 1, 14, "Danmark mister Norge"], [1814, 7, 29, "Alle børn får pligt til undervisning"], [1847, 6, 26, "Danmarks første jernbane åbner, fra København til Roskilde"],
  [1848, 3, 0, "Treårskrigen bryder ud"], [1849, 6, 5, "Danmark får sin første grundlov"], [1853, 6, 0, "Kolera i København"], [1864, 4, 18, "Slaget ved Dybbøl"],
  [1865, 9, 7, "Jernbanen over Fyn åbner"], [1872, 11, 13, "Stormfloden i Østersøen"], [1901, 7, 24, "Systemskiftet: regeringen skal have flertallet med sig"],
  [1914, 8, 1, "Første verdenskrig bryder ud. Danmark er neutralt"], [1915, 6, 5, "Kvinder får stemmeret til Rigsdagen"], [1918, 10, 0, "Den spanske syge rammer Danmark"],
  [1920, 6, 15, "Genforeningen med Sønderjylland"], [1935, 5, 14, "Den gamle Lillebæltsbro åbner"], [1940, 4, 9, "Danmark besættes"], [1945, 5, 5, "Danmark er frit igen"],
  [1953, 6, 5, "Ny grundlov, og kvinder kan arve tronen"], [1969, 7, 20, "De første mennesker på Månen"], [1973, 1, 1, "Danmark bliver medlem af EF"], [1998, 6, 14, "Storebæltsbroen åbner for biler"]];

const PAA = new Set(["helnæs", "samsø", "fyn", "ærø", "langeland", "møn", "lolland", "falster", "bornholm", "sjælland", "thurø", "tåsinge", "hindsholm", "læsø", "fanø", "als", "mors", "amager", "rörö", "drejø", "skarø", "avernakø", "lyø", "strynø", "bågø", "romsø", "sejerø", "anholt", "salling", "djursland", "mols"]);

const aarAf = h => { if (!h) return null; const m = String(h.dato || (typeof h === "string" ? h : "")).match(/(\d{4})/); return m ? +m[1] : null; };
const fuld = h => { const m = String((h && h.dato) || "").match(/^(\d{4})-(\d{2})-(\d{2})$/); return m ? [+m[1], +m[2], +m[3]] : null; };
const cirka = h => !!h && /^(ca\.|før|efter)/.test(String(h.dato || ""));
const navn = p => p ? (((p.fornavn || "") + " " + (p.efternavn || "")).trim() || "Uden navn") : "Ukendt";
const fornavn = p => ((p && p.fornavn) || navn(p)).trim().split(/\s+/)[0];
const tegn = s => s.charAt(0).toUpperCase() + s.slice(1);
const ejer = s => s + (/[sxz]$/i.test(s) ? "'" : "s");
const og = l => l.length < 2 ? l.join("") : l.slice(0, -1).join(", ") + " og " + l[l.length - 1];
const norm = s => String(s || "").toLowerCase().replace(/"[^"]*"/g, " ").replace(/aa/g, "å").replace(/[^a-zæøåäö ]/g, " ").replace(/\s+/g, " ").trim();
const tal = n => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".");

function datoOrd(h) { // "den 9. juni 1910", "i 1870", "omkring 1843"
  if (!h || !h.dato) return "";
  let s = String(h.dato), f = "";
  if (s.startsWith("ca. ")) { f = "omkring "; s = s.slice(4); } else if (s.startsWith("før ")) { f = "før "; s = s.slice(4); } else if (s.startsWith("efter ")) { f = "efter "; s = s.slice(6); }
  let m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/); if (m) return f + (f ? "" : "den ") + (+m[3]) + ". " + MDR[+m[2] - 1] + " " + m[1];
  m = s.match(/^(\d{4})-(\d{2})$/); if (m) return (f || "i ") + MDR[+m[2] - 1] + " " + m[1];
  if (/^\d{4}$/.test(s)) return (f || "i ") + s;
  return f + s;
}
function iSted(s) { // "i Horne", "på Helnæs", "på Gamby Mark, Hårslev"
  s = String(s || "").trim(); if (!s) return "";
  const foerste = s.split(",")[0].trim().toLowerCase();
  return (PAA.has(foerste) || /\bmark$/.test(foerste) || /(gade|vej|stræde|torv|allé) ?\d*$/.test(foerste) && !/\d$/.test(foerste) ? "på " : "i ") + s;
}

function lavViden(T) {
  const P = T.personer || {}, F = T.familier || {};
  const X = {}; // indeks: ét opslag pr. person i stedet for at gennemgå alle familier hver gang
  Object.keys(P).forEach(i => X[i] = { f: [], b: [], p: [], s: [], gift: {} });
  Object.values(F).forEach(f => {
    const pa = (f.partnere || []).filter(x => P[x]), bo = (f.boern || []).filter(x => P[x]);
    pa.forEach(a => { bo.forEach(b => { if (!X[a].b.includes(b)) X[a].b.push(b); if (!X[b].f.includes(a)) X[b].f.push(a); });
      pa.forEach(b => { if (a !== b) { if (!X[a].p.includes(b)) X[a].p.push(b); if (f.gift) X[a].gift[b] = f.gift; } }); });
    bo.forEach(a => bo.forEach(b => { if (a !== b && !X[a].s.includes(b)) X[a].s.push(b); }));
  });
  Object.keys(P).forEach(i => { X[i].f.forEach(a => X[a].b.forEach(b => { if (b !== i && !X[i].s.includes(b)) X[i].s.push(b); })); }); // halvsøskende
  const efterAar = (a, b) => (aarAf(P[a].foedt) || 9999) - (aarAf(P[b].foedt) || 9999);
  Object.values(X).forEach(x => { x.b.sort(efterAar); x.s.sort(efterAar); });
  const koen = i => (P[i] || {}).koen || "";
  function farMor(i) { let far = null, mor = null; const l = (X[i] || { f: [] }).f;
    l.forEach(x => { if (koen(x) === "M" && !far) far = x; else if (koen(x) === "K" && !mor) mor = x; });
    l.forEach(x => { if (x === far || x === mor) return; if (!far) far = x; else if (!mor) mor = x; }); return [far, mor]; }
  const foedt = i => { const p = P[i] || {}; return aarAf(p.foedt) ? p.foedt : aarAf(p.doebt) ? p.doebt : p.foedt || null; };
  const doed = i => { const p = P[i] || {}; return aarAf(p.doed) ? p.doed : aarAf(p.begravet) ? p.begravet : p.doed || null; };
  const K = (i, m, k, u) => koen(i) === "M" ? m : koen(i) === "K" ? k : u;

  // ------------------------------------------------------------------ SLÆGTSKAB
  // § foran et ord betyder "din/dit" (eller fx "Karens"), som sættes ind til sidst
  function aner(i) { const ud = new Map([[i, { d: 0, vej: [i] }]]); let lag = [i];
    while (lag.length) { const n = []; lag.forEach(x => { const o = ud.get(x); X[x].f.forEach(y => { if (!ud.has(y)) { ud.set(y, { d: o.d + 1, vej: [...o.vej, y] }); n.push(y); } }); }); lag = n; }
    return ud; }
  function aneOrd(vej) { const n = vej.length - 1, sidst = vej[n];
    if (n === 1) return K(sidst, "far", "mor", "forælder");
    if (n === 2) { const a = K(vej[1], "far", "mor", ""), b = K(sidst, "far", "mor", ""); return a && b ? a + b : "bedsteforælder"; }
    const s = K(sidst, "oldefar", "oldemor", "oldeforælder"); return n === 3 ? s : n === 4 ? "tip" + s : (n - 3) + " × tip" + s; }
  function aneFlertal(n) { return n === 1 ? "forældre" : n === 2 ? "bedsteforældre" : n === 3 ? "oldeforældre" : n === 4 ? "tipoldeforældre" : (n - 3) + " × tipoldeforældre"; }
  function efterOrd(n, i) { return n === 1 ? K(i, "søn", "datter", "barn") : n === 2 ? "barnebarn" : n === 3 ? "oldebarn" : n === 4 ? "tipoldebarn" : (n - 3) + " × tipoldebarn"; }
  function blod(a, b) { // hvad er b for a?
    if (a === b) return null;
    const A = aner(a), B = aner(b); let bedst = null; const faelles = [];
    A.forEach((x, i) => { const y = B.get(i); if (!y) return; const s = x.d + y.d; if (!bedst || s < bedst.s || (s === bedst.s && Math.abs(x.d - y.d) < Math.abs(bedst.da - bedst.db))) bedst = { s, da: x.d, db: y.d, i }; });
    if (!bedst) return null;
    A.forEach((x, i) => { const y = B.get(i); if (y && x.d === bedst.da && y.d === bedst.db) faelles.push(i); });
    const { da, db } = bedst, va = A.get(bedst.i).vej, vb = B.get(bedst.i).vej, r = { da, db, faelles };
    if (db === 0) r.ord = "§" + aneOrd(va);
    else if (da === 0) r.ord = "§" + efterOrd(db, b);
    else if (da === 1 && db === 1) { const halv = faelles.length === 1 && X[a].f.length > 1 && X[b].f.length > 1; r.halv = halv; r.ord = "§" + (halv ? "halv" : "") + K(b, "bror", "søster", "søskende"); }
    else if (db === 1) { const s = K(b, "bror", "søster", "søskende");
      if (da === 2) r.ord = "§" + (koen(va[1]) === "M" ? K(b, "farbror", "faster", "fars søskende") : koen(va[1]) === "K" ? K(b, "morbror", "moster", "mors søskende") : s + " til din forælder");
      else r.ord = s + " til §" + aneOrd(va.slice(0, da)); }
    else if (da === 1) r.ord = db === 2 ? "§" + K(b, "nevø", "niece", "søskendebarn") : efterOrd(db - 1, b) + " af §" + K(vb[db - 1], "bror", "søster", "søskende");
    else { const n = Math.min(da, db); const f = i => n === 2 ? K(i, "fætter", "kusine", "fætter eller kusine") : n === 3 ? K(i, "grandfætter", "grandkusine", "grandfætter eller -kusine") : K(i, "fjern fætter", "fjern kusine", "fjern slægtning");
      if (da === db) r.ord = "§" + f(b);
      else if (da < db) r.ord = efterOrd(db - da, b) + " af §" + f(vb[db - da]);
      else r.ord = f(b) + " til §" + aneOrd(va.slice(0, da - db + 1)); }
    if (db === 0 && da > 2) r.vejOrd = kaedeOrd(va.slice(1).map(i => K(i, "far", "mor", "forælder")));
    r.vej = [...va, ...vb.slice(0, -1).reverse()];
    return r;
  }
  const gift = (a, b) => (X[a] && X[a].gift[b]) || null;
  const partnerOrd = (a, b) => gift(a, b) ? K(b, "mand", "kone", "ægtefælle") : "partner";
  function kaede(a, b) { // korteste vej gennem familien, også ad giftede bånd
    const D = new Map([[a, 0]]), fra = new Map(), klar = new Set();
    for (;;) { let u = null, du = Infinity; D.forEach((d, i) => { if (!klar.has(i) && d < du) { du = d; u = i; } });
      if (u === null) return null; if (u === b) break; klar.add(u);
      const nabo = []; X[u].f.forEach(v => nabo.push([v, 1, K(v, "far", "mor", "forælder")])); X[u].b.forEach(v => nabo.push([v, 1, K(v, "søn", "datter", "barn")]));
      X[u].s.forEach(v => nabo.push([v, 1.2, K(v, "bror", "søster", "søskende")])); X[u].p.forEach(v => nabo.push([v, 1.9, partnerOrd(u, v)]));
      nabo.forEach(([v, w, o]) => { if (du + w < (D.has(v) ? D.get(v) : Infinity)) { D.set(v, du + w); fra.set(v, [u, o]); } }); }
    const led = []; let x = b; while (x !== a) { const [u, o] = fra.get(x); led.unshift({ pid: x, ord: o }); x = u; } return led;
  }
  function kaedeOrd(ord) { // ["far","søster","mand"] → "fasters mand"
    const slaa = { "far far": "farfar", "far mor": "farmor", "mor far": "morfar", "mor mor": "mormor", "far bror": "farbror", "far søster": "faster", "mor bror": "morbror", "mor søster": "moster" };
    const u = []; for (let i = 0; i < ord.length; i++) { const to = slaa[ord[i] + " " + ord[i + 1]]; if (to) { u.push(to); i++; } else u.push(ord[i]); }
    return u.map((o, i) => i < u.length - 1 ? o + "s" : o).join(" "); }
  function slaegtskab(a, b) {
    if (!P[a] || !P[b]) return null; if (a === b) return { ord: "", tekst: "", samme: true, led: [], faelles: [] };
    let o = "", type = "gift", r = blod(a, b);
    if (r) { o = r.ord; type = "blod"; }
    else if (X[a].p.includes(b)) o = "§" + partnerOrd(a, b);
    else {
      const kand = [];
      X[b].p.forEach(p => { const x = blod(a, p); if (!x) return;
        const g = gift(b, p) ? "gift med" : "partner til";
        kand.push([x.da + x.db, x.da === 1 && x.db === 1 ? "§" + K(b, "svoger", "svigerinde", "svoger eller svigerinde") : x.da === 0 && x.db === 1 ? "§" + K(b, "svigersøn", "svigerdatter", "svigerbarn") : g + " " + x.ord]); });
      X[a].p.forEach(p => { const x = blod(p, b); if (!x) return; const mig = partnerOrd(a, p);
        kand.push([x.da + x.db, x.db === 0 && x.da === 1 ? "§" + K(b, "svigerfar", "svigermor", "svigerforælder") : x.da === 1 && x.db === 1 ? "§" + K(b, "svoger", "svigerinde", "svoger eller svigerinde")
          : x.da === 0 && x.db === 1 ? "§" + K(b, "stedsøn", "steddatter", "stedbarn") : x.ord.startsWith("§") ? "§" + mig + "s " + x.ord.slice(1) : x.ord.replace("§", "§" + mig + "s ")]); });
      kand.sort((x, y) => x[0] - y[0]); if (kand.length) o = kand[0][1];
    }
    const led = kaede(a, b); if (!o && !led) return null;
    if (!o) { o = "§" + kaedeOrd(led.map(l => l.ord)); type = "langt"; }
    const mig = a === T.rod, s = o.replace(/§(\S+)/, (m, w) => mig ? (/^\d/.test(w) ? "din " : /barn$/.test(w) ? "dit " : "din ") + w : ejer(fornavn(P[a])) + " " + w);
    return { ord: o, tekst: tegn(s), type, halv: !!(r && r.halv), faelles: r && r.da && r.db ? r.faelles : [], da: r ? r.da : null, db: r ? r.db : null, led: led || [],
      vejOrd: r && r.vejOrd ? (mig ? "din " : ejer(fornavn(P[a])) + " ") + r.vejOrd : "", faellesOrd: r && r.da > 1 && r.db > 1 ? (r.da === r.db ? "Jeres fælles " + aneFlertal(r.da) : "Jeres fælles aner") : "" };
  }

  // ------------------------------------------------------------------ LIVSFORLØB
  function alder(i, h) { const f = foedt(i), a = aarAf(f), b = aarAf(h); if (!a || !b || /^(før|efter)/.test(String((h && h.dato) || ""))) return null; const x = fuld(f), y = fuld(h); let n = b - a;
    if (x && y) { if (y[1] < x[1] || (y[1] === x[1] && y[2] < x[2])) n--; return { n, praecis: true }; } return { n, praecis: false }; }
  const alderOrd = a => !a || a.n < 0 ? "" : a.n === 0 && a.praecis ? "under 1 år" : (a.praecis ? "" : "ca. ") + a.n + " år";
  const sort = (h, d) => { const x = fuld(h); if (x) return x[0] * 10000 + x[1] * 100 + x[2]; const m = String((h && h.dato) || "").match(/^(\d{4})-(\d{2})$/); return m ? +m[1] * 10000 + +m[2] * 100 + 15 : (aarAf(h) || 0) * 10000 + d; };
  function folketaellinger(i) { const set = {}; ((P[i] || {}).kilder || []).forEach(k => { const m = String(k.navn || "").match(/^Folketælling (\d{4}),?\s*(.*)$/i); if (!m || set[m[1]]) return;
      const usikker = /sandsynlig|måske/i.test(m[2]); set[m[1]] = { aar: +m[1], sted: m[2].replace(/\s*\([^)]*\)\s*/g, " ").replace(/,?\s*opslag \d+/i, "").trim(), url: k.url || "", usikker }; });
    return Object.values(set).sort((a, b) => a.aar - b.aar); }
  function konfirmeret(i) { for (const k of (P[i] || {}).kilder || []) { const m = String(k.navn || "").match(/konfirmerede?\s+(?:drenge|piger)?\s*(\d{4})/i); if (m) return { aar: +m[1], url: k.url || "" }; } return null; }
  function tidslinje(i, valg) {
    const p = P[i], E = []; if (!p) return E; valg = valg || {};
    const ny = (h, ik, tekst, type, mere) => { if (!h || (!aarAf(h) && !h.sted)) return; const a = type === "foedt" || !aarAf(h) ? null : alder(i, h); E.push(Object.assign({ h, aar: aarAf(h), ik, tekst, type, alder: a, alderOrd: alderOrd(a) }, mere || {})); };
    ny(p.foedt, "🍼", "Født", "foedt", { s: sort(p.foedt, 1) }); ny(p.doebt, "💧", "Døbt", "doebt", { s: sort(p.doebt, 2) });
    const d = aarAf(doed(i)), f = aarAf(foedt(i));
    X[i].f.forEach(x => { const h = doed(x), a = aarAf(h); if (a && f && a >= f && (!d || a <= d)) ny({ dato: h.dato }, "🕯️", K(x, "Faren", "Moren", "Forælderen") + " døde", "familie", { pid: x, s: sort(h, 900) }); });
    X[i].p.forEach(x => { const g = gift(i, x); if (g && aarAf(g)) ny(g, "💍", "Gift med " + navn(P[x]), "gift", { pid: x, s: sort(g, 500) });
      const h = doed(x), a = aarAf(h); if (a && (!d || a < d || (a === d && sort(h, 0) < sort(doed(i), 0)))) ny({ dato: h.dato }, "🕯️", K(x, "Manden", "Konen", "Partneren").replace("Manden", gift(i, x) ? "Manden" : "Partneren").replace("Konen", gift(i, x) ? "Konen" : "Partneren") + (P[x].fornavn ? " " + P[x].fornavn : "") + " døde", "familie", { pid: x, s: sort(h, 900) }); });
    X[i].b.forEach(x => { const h = foedt(x); if (aarAf(h)) ny({ dato: h.dato }, "👶", K(x, "Sønnen", "Datteren", "Barnet") + " " + (P[x].fornavn || "uden navn") + " blev født", "barn", { pid: x, s: sort(h, 300) });
      const dh = doed(x), da = aarAf(dh); if (da && (!d || da < d || (da === d && sort(dh, 0) < sort(doed(i), 0)))) ny({ dato: dh.dato }, "🕯️", K(x, "Sønnen", "Datteren", "Barnet") + " " + (P[x].fornavn || "uden navn") + " døde", "familie", { pid: x, s: sort(dh, 900) }); });
    const k = konfirmeret(i); if (k) ny({ dato: String(k.aar) }, "⛪", "Konfirmeret", "kilde", { url: k.url, s: k.aar * 10000 + 450 });
    folketaellinger(i).forEach(x => ny({ dato: String(x.aar), sted: x.sted }, "📜", x.usikker ? "Sandsynligvis i folketællingen" : "I folketællingen", "kilde", { url: x.url, s: x.aar * 10000 + 201 }));
    ny(p.doed, "✝︎", "Død", "doed", { s: sort(p.doed, 9990) }); ny(p.begravet, "⚱︎", "Begravet", "begravet", { s: sort(p.begravet, 9995) });
    if (valg.danmark && f) { const slut = d || (p.lever === true ? 9999 : f + 75); DANMARK.forEach(([a, m, dag, t]) => { if (a > f + 4 && a <= slut) E.push({ h: { dato: String(a) }, aar: a, ik: "🇩🇰", tekst: t, type: "danmark", alder: { n: a - f, praecis: false }, alderOrd: "ca. " + (a - f) + " år", s: a * 10000 + m * 100 + dag }); }); }
    return E.sort((a, b) => a.s - b.s);
  }

  // ------------------------------------------------------------------ LIVSHISTORIE (kun det, der står i træet)
  function historie(i) {
    const p = P[i]; if (!p) return []; const A = [], lever = p.lever === true, han = K(i, "Han", "Hun", fornavn(p)), ham = K(i, "ham", "hende", fornavn(p));
    const [far, mor] = farMor(i), n = navn(p);
    let s = ""; const f = foedt(i), hvor = iSted((p.foedt || {}).sted), forael = [far, mor].filter(Boolean).map(x => navn(P[x]));
    const barn = K(i, "søn", "datter", "barn");
    if (aarAf(f) || hvor) { s = n + (lever ? " er født" : " blev født") + (aarAf(f) ? " " + datoOrd(f) : "") + (hvor ? " " + hvor + (forael.length && hvor.includes(",") ? "," : "") : "") + (forael.length ? " som " + barn + " af " + og(forael) : "") + "."; }
    else s = forael.length ? n + (lever ? " er " : " var ") + barn + " af " + og(forael) + "." : "Om " + n + " ved vi ikke, hvor og hvornår " + han.toLowerCase().replace(fornavn(p).toLowerCase(), fornavn(p)) + " blev født.";
    if (aarAf(p.doebt) && aarAf(p.foedt)) s += " " + han + " blev døbt " + datoOrd(p.doebt) + (p.doebt.sted ? " " + iSted(p.doebt.sted) : "") + ".";
    const so = X[i].s; if (so.length) { const alle = [i, ...so], kendt = alle.every(x => aarAf(foedt(x)));
      if (kendt && so.length > 1) { const r = alle.slice().sort((a, b) => sort(foedt(a), 0) - sort(foedt(b), 0)).indexOf(i) + 1; s += " " + han + (lever ? " er" : " var") + (r === 1 ? " den ældste" : r === alle.length ? " den yngste" : " nummer " + r) + " af " + tal(alle.length) + " kendte søskende."; }
      else s += " " + han + (lever ? " har " : " havde ") + (so.length === 1 ? K(so[0], "broren ", "søsteren ", "søskendet ") + P[so[0]].fornavn : so.length + " kendte søskende: " + og(so.slice(0, 8).map(x => P[x].fornavn || "uden navn")) + (so.length > 8 ? " m.fl." : "")) + "."; }
    A.push(s);
    const ft = folketaellinger(i).filter(x => !x.usikker), k = konfirmeret(i), B = [];
    if (k) B.push(han + " blev konfirmeret i " + k.aar + ".");
    if (p.erhverv) B.push(han + (lever ? " er " : " var ") + p.erhverv.charAt(0).toLowerCase() + p.erhverv.slice(1).replace(/\.$/, "") + ".");
    const med = ft.filter(x => x.sted); if (med.length) { const g = []; med.forEach(x => { const u = g[g.length - 1]; if (u && u.sted === x.sted) u.aar.push(x.aar); else g.push({ sted: x.sted, aar: [x.aar] }); });
      B.push((med.length === 1 ? "I folketællingen " : "I folketællingerne kan man finde " + ham + " ") + og(g.map(x => (med.length === 1 ? "i " + x.aar[0] + " står " + han.toLowerCase().replace(fornavn(p).toLowerCase(), fornavn(p)) + " " + iSted(x.sted) : iSted(x.sted) + (x.sted.includes(",") ? ", i " : " i ") + og(x.aar.map(String))))) + "."); }
    if (B.length) A.push(B.join(" "));
    const foerst = x => { const g = gift(i, x), b = X[i].b.filter(y => X[y].f.includes(x)).map(y => sort(foedt(y), 0)).filter(Boolean); return g && aarAf(g) ? sort(g, 0) : b.length ? Math.min(...b) : 1e9; };
    const C = []; X[i].p.slice().sort((a, b) => foerst(a) - foerst(b)).forEach(x => { const g = gift(i, x), px = P[x], bo = X[i].b.filter(b => X[b].f.includes(x)); let t = "";
      if (g) t = han + " blev gift med " + navn(px) + (aarAf(g) ? " " + datoOrd(g) : "") + (g.sted ? " " + iSted(g.sted) : "") + ".";
      if (bo.length) t += (t ? " De" : " Sammen med " + navn(px)) + (t ? " fik " : (lever ? " har " + han.toLowerCase() + " " : " fik " + han.toLowerCase() + " ")) + (bo.length === 1 ? K(bo[0], "sønnen ", "datteren ", "barnet ") : bo.length + " børn: ") + og(bo.map(b => (P[b].fornavn || "uden navn") + (aarAf(foedt(b)) ? " (" + (cirka(foedt(b)) ? "ca. " : "") + aarAf(foedt(b)) + ")" : ""))) + ".";
      else if (!t) t = han + (lever ? " er partner til " : " var partner til ") + navn(px) + ".";
      C.push(t.trim()); });
    const alene = X[i].b.filter(b => X[b].f.length === 1); if (alene.length) C.push(han + (lever ? " har" : " fik") + (X[i].p.length ? " også " : " ") + (alene.length === 1 ? K(alene[0], "sønnen ", "datteren ", "barnet ") : "børnene ") + og(alene.map(b => P[b].fornavn || "uden navn")) + ".");
    if (C.length) A.push(C.join(" "));
    if (!lever && (aarAf(p.doed) || (p.doed || {}).sted || aarAf(p.begravet) || (p.begravet || {}).sted)) { let t = ""; const a = alder(i, p.doed);
      if (aarAf(p.doed) || (p.doed || {}).sted) t = han + " døde" + (aarAf(p.doed) ? " " + datoOrd(p.doed) : "") + (p.doed.sted ? " " + iSted(p.doed.sted) : "") + (a && a.n >= 0 ? ", " + (a.praecis ? (a.n ? a.n + " år" : "under et år") : "omkring " + a.n + " år") + " gammel" : "") + ".";
      if (aarAf(p.begravet) || (p.begravet || {}).sted) t += (t ? " " : "") + han + " blev begravet" + (aarAf(p.begravet) ? " " + datoOrd(p.begravet) : "") + (p.begravet.sted ? " " + iSted(p.begravet.sted) : "") + ".";
      A.push(t); }
    return A;
  }

  // ------------------------------------------------------------------ TJEK TRÆET
  function tjek(iAar) {
    const U = [], nu = iAar || new Date().getFullYear(), ids = Object.keys(P);
    const ny = (alvor, kode, pids, tekst, ret) => U.push({ id: kode + ":" + pids.join("-"), alvor, kode, pids, tekst, ret: ret || null });
    const foer = (a, b, slaek) => { const x = fuld(a), y = fuld(b); if (x && y) return Date.UTC(x[0], x[1] - 1, x[2]) < Date.UTC(y[0], y[1] - 1, y[2]) - (slaek || 0) * 864e5; const m = aarAf(a), n = aarAf(b); return !!m && !!n && m < n - ((cirka(a) || cirka(b)) ? 2 : 0) - Math.ceil((slaek || 0) / 365); };
    ids.forEach(i => { const p = P[i], n = navn(p), f = foedt(i), d = doed(i), fa = aarAf(f), da = aarAf(d);
      if (fa && da && foer(d, f)) ny("fejl", "doed-foer-foedt", [i], n + " er død, før " + K(i, "han", "hun", "vedkommende") + " blev født");
      if (aarAf(p.foedt) && aarAf(p.doebt) && foer(p.doebt, p.foedt)) ny("fejl", "doebt-foer-foedt", [i], n + " er døbt, før " + K(i, "han", "hun", "vedkommende") + " blev født");
      if (aarAf(p.doed) && aarAf(p.begravet) && foer(p.begravet, p.doed)) ny("fejl", "begravet-foer-doed", [i], n + " er begravet, før " + K(i, "han", "hun", "vedkommende") + " døde");
      if (fa && da && da - fa > 105) ny("advarsel", "meget-gammel", [i], n + " blev " + (da - fa) + " år. Tjek, om årstallene er rigtige");
      if (p.lever === true && da) ny("fejl", "lever-og-doed", [i], n + " står både som levende og med en dødsdato", { lever: false });
      else if (p.lever !== false && !da && fa && nu - fa > 105) ny("advarsel", "for-gammel-til-at-leve", [i], n + " er født for " + (nu - fa) + " år siden, men er ikke markeret som afdød", { lever: false });
      if (fa && fa > nu) ny("fejl", "fremtid", [i], n + " har en fødselsdato i fremtiden");
      if (!p.koen) ny("info", "koen", [i], n + " mangler køn", { koen: true });
      if (!X[i].f.length && !X[i].b.length && !X[i].p.length && !X[i].s.length) ny("info", "loes", [i], n + " er ikke koblet til nogen");
      X[i].f.forEach(x => { const xf = foedt(x), xa = aarAf(xf), xd = doed(x), k = koen(x) === "K", r = K(x, "faren", "moren", "forælderen"), nx = navn(P[x]);
        if (fa && xa) { const a = fa - xa, sl = cirka(f) || cirka(xf) ? 2 : 0;
          if (a < 0) ny("fejl", "foraelder-yngre", [i, x], n + " er født før " + r + " " + nx);
          else if (a < 14 - sl) ny("fejl", "foraelder-ung", [i, x], nx + " var kun " + a + " år, da " + n + " blev født");
          else if (a > (k ? 50 : 75) + sl) ny(a > (k ? 55 : 85) + sl ? "fejl" : "advarsel", "foraelder-gammel", [i, x], nx + " var " + a + " år, da " + n + " blev født"); }
        if (fa && aarAf(xd) && foer(xd, f, k ? 0 : 300)) ny("fejl", "efter-doed", [i, x], n + " er født, efter at " + r + " " + nx + " døde"); });
      X[i].p.forEach(x => { if (i > x) return; const g = gift(i, x); if (g && aarAf(g)) [i, x].forEach(y => { const a = alder(y, g); if (a && a.n < 15) ny("fejl", "ung-gift", [i, x], navn(P[y]) + (a.n < 0 ? " er blevet gift med " + navn(P[y === i ? x : i]) + ", før " + K(y, "han", "hun", "vedkommende") + " blev født" : " var kun " + a.n + " år ved brylluppet med " + navn(P[y === i ? x : i]))); const yd = doed(y); if (aarAf(yd) && foer(yd, g)) ny("fejl", "gift-efter-doed", [i, x], navn(P[y]) + " døde før brylluppet med " + navn(P[y === i ? x : i])); });
        const a = aarAf(foedt(i)), b = aarAf(foedt(x)); if (a && b && Math.abs(a - b) > 35) ny("advarsel", "stor-forskel", [i, x], "Der er " + Math.abs(a - b) + " år mellem " + n + " og " + navn(P[x])); });
      const af = fuld(P[i].foedt); if (af) X[i].s.forEach(x => { if (i > x) return; const b = fuld(P[x].foedt), m = X[i].f.find(y => koen(y) === "K" && X[x].f.includes(y)); if (!b || !m) return; const dg = Math.abs(Date.UTC(af[0], af[1] - 1, af[2]) - Date.UTC(b[0], b[1] - 1, b[2])) / 864e5; if (dg > 2 && dg < 215) ny("fejl", "for-taet", [i, x], n + " og " + navn(P[x]) + " er født med kun " + Math.round(dg) + " dage imellem, men har samme mor"); });
    });
    // står nogen der to gange?
    const g = {}; ids.forEach(i => { const p = P[i], a = aarAf(foedt(i)); const nv = norm(navn(p)); if (!a || nv.split(" ").length < 2) return; (g[nv] = g[nv] || []).push([i, a]); });
    Object.values(g).forEach(l => { for (let a = 0; a < l.length; a++) for (let b = a + 1; b < l.length; b++) { const [i, x] = l[a], [j, y] = l[b]; if (Math.abs(x - y) > 2) continue; const f1 = fuld(foedt(i)), f2 = fuld(foedt(j)); if (f1 && f2 && f1.join() !== f2.join()) continue;
      const s1 = X[i].f, s2 = X[j].f, ens = s1.some(q => s2.includes(q)); if (!ens && s1.length && s2.length && !s1.some(q => s2.some(w => norm(navn(P[q])) === norm(navn(P[w]))))) continue;
      const u1 = ((P[i].foedt || {}).sted || ""), u2 = ((P[j].foedt || {}).sted || ""); if (!ens && u1 && u2 && !norm(u1).split(" ").some(w => w.length > 3 && w !== "sogn" && norm(u2).split(" ").includes(w))) continue;
      ny("advarsel", "dobbelt", [i, j], navn(P[i]) + " (" + x + ") står måske to gange"); } });
    const V = { fejl: 0, advarsel: 1, info: 2 }; return U.sort((a, b) => V[a.alvor] - V[b.alvor] || a.kode.localeCompare(b.kode));
  }

  // ------------------------------------------------------------------ HVOR LANGT ER JEG, OG HVAD ER NÆSTE SKRIDT?
  function fremdrift(i, maks) { const A = aner(i), t = {}; A.forEach(x => { if (x.d) t[x.d] = (t[x.d] || 0) + 1; }); const ud = []; for (let n = 1; n <= (maks || 8); n++) { if (!t[n] && n > 3) break; ud.push({ n, navn: tegn(aneFlertal(n)), har: t[n] || 0, af: 2 ** n }); } return ud; }
  function naeste(i) { const A = aner(i), ud = [];
    A.forEach((x, j) => { if (!x.d) return; const p = P[j], f = foedt(j), a = aarAf(f), sted = (p.foedt || {}).sted || ""; const link = (p.kilder || []).map(k => String(k.url || "").match(/danishfamilysearch\.dk\/churchbook\/(sogn\d+)/)).find(Boolean);
      const kb = link ? "https://www.danishfamilysearch.dk/churchbook/" + link[1] : ""; const [far, mor] = farMor(j), vaegt = x.d * 10;
      if (!far && !mor) ud.push({ pid: j, v: vaegt, ik: "🌱", titel: "Find forældrene til " + navn(p), tekst: a && fuld(p.foedt) && sted ? "Slå dåben op i kirkebogen for " + sted + " i " + a + ". Der står begge forældre." : a && sted ? "Led efter dåben i kirkebogen for " + sted + " omkring " + a + "." : a ? "Fødestedet mangler. Folketællingerne fra 1845 og frem skriver, hvor man er født." : "Begynd med fødselsåret. Det står i en folketælling eller ved vielsen.", url: kb });
      else if (!far || !mor) ud.push({ pid: j, v: vaegt + 2, ik: "🌱", titel: "Find " + (far ? "moren" : "faren") + " til " + navn(p), tekst: sted && a ? "Dåben i " + sted + " " + (fuld(p.foedt) ? "i " : "omkring ") + a + " nævner som regel begge." : "Dåben nævner som regel begge forældre.", url: kb });
      if (a && !fuld(p.foedt)) ud.push({ pid: j, v: vaegt + 5, ik: "🍼", titel: "Find fødselsdagen for " + navn(p), tekst: (sted ? "Kirkebogen for " + sted + " omkring " + a : "Kirkebogen omkring " + a) + ". Folketællingerne fra 1901 og 1906 til 1925 skriver også fødselsdagen.", url: kb });
      if (p.lever === false && !aarAf(p.doed)) { const sidste = folketaellinger(j).filter(k => !k.usikker).pop(); ud.push({ pid: j, v: vaegt + 6, ik: "✝︎", titel: "Find ud af, hvornår " + navn(p) + " døde", tekst: sidste ? "Står sidst i folketællingen " + sidste.aar + (sidste.sted ? " " + iSted(sidste.sted) : "") + ". Led i kirkebogen over døde derefter." : "Led i kirkebogen over døde i sognet, eller i dødsattester fra 1857 og frem.", url: kb }); } });
    return ud.sort((a, b) => a.v - b.v); }

  // ------------------------------------------------------------------ MÆRKEDAGE
  function maerkedage(idag, valg) { idag = idag || new Date(); valg = valg || {}; const y0 = idag.getFullYear(), d0 = Date.UTC(y0, idag.getMonth(), idag.getDate()), ud = [], linje = T.rod && P[T.rod] ? aner(T.rod) : new Map();
    const naar = (m, d) => { let y = y0, t = Date.UTC(y, m - 1, d); if (t < d0) t = Date.UTC(++y, m - 1, d); return { y, om: Math.round((t - d0) / 864e5), m: new Date(t).getUTCMonth() + 1, d: new Date(t).getUTCDate() }; };
    const ny = (h, type, ik, pids, tekst, lever) => { const x = fuld(h); if (!x) return; const n = naar(x[1], x[2]), aar = n.y - x[0]; if (aar < 1) return; ud.push({ ...n, aar, type, ik, pids, tekst: tekst(aar), rund: aar % 10 === 0 || (aar > 100 && aar % 25 === 0) || (lever && aar === 18), lever }); };
    Object.keys(P).forEach(i => { const p = P[i], lever = p.lever === true || (p.lever !== false && !aarAf(doed(i)) && aarAf(p.foedt) && y0 - aarAf(p.foedt) < 80), vaek = p.lever === false || !!aarAf(doed(i)) || (!!aarAf(foedt(i)) && y0 - aarAf(foedt(i)) > 110);
      if (lever) ny(p.foedt, "foedselsdag", "🎂", [i], a => navn(p) + " fylder " + a + " år", true);
      else if (vaek && (linje.has(i) || valg.alle)) { ny(p.foedt, "mindes", "🍼", [i], a => "Det er " + a + " år siden, " + navn(p) + " blev født", false); ny(p.doed, "mindes", "🕯️", [i], a => "Det er " + a + " år siden, " + navn(p) + " døde", false); }
      X[i].p.forEach(x => { if (i > x) return; const g = gift(i, x); if (g && p.lever === true && P[x].lever === true) { const N = { 12.5: "", 25: "Sølvbryllup", 50: "Guldbryllup", 60: "Diamantbryllup", 70: "Jernbryllup" }; ny(g, "bryllup", "💍", [i, x], a => (N[a] ? N[a] + ": " : "") + navn(p) + " og " + navn(P[x]) + " har været gift i " + a + " år", true); } }); });
    return ud.sort((a, b) => a.om - b.om || (b.lever ? 1 : 0) - (a.lever ? 1 : 0)); }

  // ------------------------------------------------------------------ STATISTIK
  function statistik() { const ids = Object.keys(P), S = { antal: ids.length, levende: 0, maend: 0, kvinder: 0, kilder: 0, medKilde: 0 };
    const for_ = { M: {}, K: {} }, eft = {}, mdr = Array(12).fill(0), erh = {}, steder = {}, lev = [], levAar = {}, foerste = { M: [], K: [] };
    ids.forEach(i => { const p = P[i]; if (p.lever === true) S.levende++; if (p.koen === "M") S.maend++; if (p.koen === "K") S.kvinder++; S.kilder += (p.kilder || []).length; if ((p.kilder || []).length) S.medKilde++;
      const fn = fornavn(p).replace(/"/g, ""); if (p.fornavn && for_[p.koen]) for_[p.koen][fn] = (for_[p.koen][fn] || 0) + 1;
      const en = (p.efternavn || "").trim().split(/\s+/).pop(); if (en) eft[en] = (eft[en] || 0) + 1; const x = fuld(p.foedt); if (x) mdr[x[1] - 1]++;
      String(p.erhverv || "").split(/,| og |\//).map(s => s.trim().toLowerCase().replace(/\s+(i|på|fra|ved)\s.*$/, "")).filter(s => s && !/sogn|amt|herred/.test(s)).forEach(s => erh[s] = (erh[s] || 0) + 1);
      const st = ((p.foedt || {}).sted || "").split(",").filter((x, n) => !n || !/\b(amt|herred)\b/i.test(x)).pop().replace(/\bsogn\b/i, "").trim(); if (st) steder[st] = (steder[st] || 0) + 1;
      const a = aarAf(foedt(i)), d = aarAf(doed(i)); const lt = a && d && d >= a ? alder(i, doed(i)) : null; if (lt) { const al = lt.n; lev.push([al, i]); const h = Math.floor(a / 50) * 50; (levAar[h] = levAar[h] || []).push(al); }
      const b = X[i].b.map(x => aarAf(foedt(x))).filter(Boolean); if (a && b.length && foerste[p.koen]) { const al = Math.min(...b) - a; if (al >= 14 && al < 60) foerste[p.koen].push(al); } });
    const top = (o, n) => Object.entries(o).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], "da")).slice(0, n), snit = l => l.length ? l.reduce((a, b) => a + b, 0) / l.length : null, voksne = lev.filter(x => x[0] >= 15).map(x => x[0]);
    lev.sort((a, b) => b[0] - a[0]);
    const born = ids.filter(i => X[i].b.length).map(i => [X[i].b.length, i]).sort((a, b) => b[0] - a[0]); const foedte = ids.map(i => [aarAf(foedt(i)), i]).filter(x => x[0]).sort((a, b) => a[0] - b[0]);
    const sete = new Set(), stoerst = born.filter(([n, i]) => { const k = X[i].b.slice().sort().join(); if (sete.has(k)) return false; sete.add(k); return true; }).slice(0, 5);
    return { ...S, fornavneM: top(for_.M, 8), fornavneK: top(for_.K, 8), efternavne: top(eft, 8), maaneder: mdr, erhverv: top(erh, 8), steder: top(steder, 8), aeldste: lev.slice(0, 5), levealder: snit(lev.map(x => x[0])), levealderVoksne: snit(voksne), levealderAntal: lev.length, voksneAntal: voksne.length,
      levealderPeriode: Object.entries(levAar).map(([h, l]) => [+h, snit(l), l.length]).sort((a, b) => a[0] - b[0]), foersteBarn: { M: [snit(foerste.M), foerste.M.length], K: [snit(foerste.K), foerste.K.length] }, stoersteFamilier: stoerst, tidligst: foedte.slice(0, 5) }; }

  return { X, farMor, foedt, doed, aner, aneFlertal, slaegtskab, kaede, tidslinje, historie, tjek, fremdrift, naeste, maerkedage, statistik, folketaellinger, alder, alderOrd };
}
const ud = { lavViden, aarAf, fuld, datoOrd, iSted, navn, tal, og, MDR };
if (typeof module !== "undefined" && module.exports) module.exports = ud; else rod.StamtraeViden = ud;
})(typeof window !== "undefined" ? window : globalThis);
