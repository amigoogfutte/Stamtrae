// Stamtræ: ✨ Overblik (mærkedage, tjek, kort, statistik, slægtsbog), viftetavlen, livsforløb og slægtskab. Beregningerne ligger i viden.js.
(function () {
"use strict";
window.StamtraeMere = function (c) { // c: det, som index.html deler ud af
const { $, el, esc, ls, toast, post, api, API } = c;
const V = window.StamtraeViden;
let gemtT = null, gemtVer = null, viden = null;
const v = () => { const T = c.T(); if (T !== gemtT || T.ver !== gemtVer) { gemtT = T; gemtVer = T.ver; viden = V.lavViden(T); } return viden; };
const P = () => c.T().personer, nv = i => c.navnId(i), mig = () => { const r = c.T().rod; return r && P()[r] ? r : ""; };
const dage = n => n === 0 ? "i dag" : n === 1 ? "i morgen" : "om " + n + " dage";
const linje = (i, under, hoejre) => `<div class="personlinje" data-pid="${i}">${c.avatarHtml(i)}<div style="flex:1;min-width:0"><div class="navn">${esc(nv(i))}</div><div class="muted">${under}</div></div>${hoejre || ""}</div>`;

// ======================================================================= SIDEN
const FANER = [["", "✨ Overblik"], ["maerkedage", "🎂 Mærkedage"], ["kort", "🗺️ Kort"], ["tjek", "🩺 Tjek træet"], ["statistik", "📊 Tal"], ["bog", "📖 Slægtsbog"]];
let fane = "";
const S = { alleDage: false, alleSkridt: false, visIgnorerede: false, bog: Object.assign({ pid: "", gen: 5, kilder: true, vifte: true }, ls.get("st_bog", {})), kortAar: null, kortVej: true };
function visOverblik(arg) {
  fane = FANER.some(f => f[0] === arg) ? arg : "";
  const top = `<div class="faneblade ikkePrint" id="oFaner">${FANER.map(([k, t]) => `<button data-of="${k}" class="${k === fane ? "aktiv" : ""}">${t}</button>`).join("")}</div>`;
  if (!Object.keys(P()).length) return `<div class="side">${top}<div class="tom"><div class="stor">🌱</div><p>Tilføj først nogle personer.</p></div></div>`;
  if (fane === "kort") return `<div class="kortside">${top}${kortHtml()}</div>`;
  return `<div class="side">${top}${({ "": forside, maerkedage: maerkedageHtml, tjek: tjekHtml, statistik: statistikHtml, bog: bogHtml })[fane]()}</div>`;
}
function forside() {
  const m = mig(), K = v(); let h = "";
  if (!m) h += `<div class="kort">Vælg først, hvem du er, under ⚙️ → Søgning → Det er mig. Så kan Stamtræ regne ud, hvordan alle er i familie med dig.</div>`;
  const fr = m ? K.fremdrift(m) : [], nd = K.maerkedage().filter(x => x.om < 60 || x.rund).slice(0, 4), tj = tjekListe().filter(x => x.alvor !== "info"), nx = m ? K.naeste(m) : [];
  if (m) h += `<div class="kort"><h3 style="margin-top:0">Så langt er du nået</h3>${fr.map(x => `<div class="frem"><span>${x.navn.replace(/^(\d+ × tipolde).*/, "$1")}</span><i><b style="width:${Math.min(100, x.har / x.af * 100)}%"></b></i><em>${x.har} af ${x.af}</em></div>`).join("")}</div>`;
  h += `<div class="toSpalter"><div class="kort"><h3 style="margin-top:0">🎂 Næste mærkedage</h3>${nd.length ? nd.map(dagHtml).join("") : '<p class="muted">Ingen de næste to måneder.</p>'}<button class="knap lille" data-of="maerkedage">Se dem alle</button></div>
    <div class="kort"><h3 style="margin-top:0">🤝 Hvem er I for hinanden?</h3><p class="muted">Vælg to fra træet, og se slægtskabet og vejen imellem dem.</p><button class="knap prim" data-o="slaegt">Vælg to personer</button>
      <h3>🩺 Tjek træet</h3><p class="muted">${tj.length ? tj.length + (tj.length === 1 ? " ting ser" : " ting ser") + " forkert ud eller bør tjekkes." : "Årstal, aldre og dubletter er gennemgået, og der er ikke fundet noget."}</p>${tj.length ? '<button class="knap lille" data-of="tjek">Se listen</button>' : ""}</div></div>`;
  if (nx.length) h += `<div class="kort"><h3 style="margin-top:0">🧭 Det næste, du kan finde</h3><p class="muted">Det, der mangler hos dine egne aner. De nærmeste står først.</p>${nx.slice(0, S.alleSkridt ? 60 : 5).map(x => `<div class="skridt"><span class="ik">${x.ik}</span><div><a href="#" data-pid="${x.pid}" class="ren"><b>${esc(x.titel)}</b></a><div class="muted">${esc(x.tekst)}</div></div>${x.url ? `<a class="knap lille" href="${c.hr(x.url)}" target="_blank" rel="noopener">Kirkebøger ↗</a>` : ""}</div>`).join("")}
    ${nx.length > 5 ? `<button class="knap lille" data-o="alleSkridt">${S.alleSkridt ? "Vis færre" : "Vis flere (" + nx.length + ")"}</button>` : ""}</div>`;
  return h;
}

// ======================================================================= MÆRKEDAGE
function dagHtml(x) { return `<div class="personlinje" data-pid="${x.pids[0]}" style="padding-left:2px"><span class="dato"><b>${x.d}</b>${V.MDR[x.m - 1].slice(0, 3)}</span><div style="flex:1;min-width:0"><div>${x.ik} ${esc(x.tekst)}</div><div class="muted">${dage(x.om)}</div></div>${x.rund ? '<span class="maerke score">rund</span>' : ""}</div>`; }
function maerkedageHtml() {
  const l = v().maerkedage(null, { alle: S.alleDage === "alle" }).filter(x => S.alleDage ? true : x.lever); let md = "", h = "";
  l.forEach(x => { const k = V.MDR[x.m - 1] + " " + x.y; if (k !== md) { md = k; h += `<div class="bogstav">${k.charAt(0).toUpperCase() + k.slice(1)}</div>`; } h += dagHtml(x); });
  const valg = [["", "Levende"], ["aner", "+ mine aner"], ["alle", "Alle i træet"]];
  return `<div class="raekke" style="justify-content:space-between"><h2>Mærkedage</h2><div class="segment" id="oDage">${valg.map(([k, t]) => `<button data-v="${k}" class="${(S.alleDage || "") === k ? "aktiv" : ""}">${t}</button>`).join("")}</div></div>
    <p class="muted">Fødselsdage og bryllupsdage det næste år. Kun dem, hvor dagen er kendt.</p>${h || '<div class="tom">Ingen dage at vise. Skriv den præcise fødselsdag på personerne, så kommer de her.</div>'}`;
}

// ======================================================================= TJEK TRÆET
const ignoreret = () => new Set(c.T().ignoreret || []);
function tjekListe(medIgnorerede) { const ig = ignoreret(); return v().tjek().filter(x => medIgnorerede ? ig.has(x.id) : !ig.has(x.id)); }
function tjekHtml() {
  const l = tjekListe(S.visIgnorerede), ig = ignoreret().size, G = [["fejl", "❗ Det kan ikke passe"], ["advarsel", "⚠️ Bør tjekkes"], ["info", "ℹ️ Mangler"]];
  let h = `<div class="raekke" style="justify-content:space-between"><h2>Tjek træet</h2>${ig ? `<button class="knap lille" data-o="visIgn">${S.visIgnorerede ? "Vis det, der skal tjekkes" : "Vis de " + ig + " skjulte"}</button>` : ""}</div>
    <p class="muted">Årstal, aldre, søskende og dubletter er regnet efter. Er noget rigtigt, som det står, så skjul det.</p>`;
  if (!l.length) return h + `<div class="tom"><div class="stor">👌</div><p>${S.visIgnorerede ? "Ingen skjulte." : "Der er ikke fundet noget at rette."}</p></div>`;
  G.forEach(([k, t]) => { const u = l.filter(x => x.alvor === k); if (!u.length) return; h += `<h3>${t} <span class="muted">(${u.length})</span></h3>`;
    u.slice(0, 80).forEach(x => { h += `<div class="kort tjekpunkt" data-tid="${esc(x.id)}"><div>${esc(x.tekst)}</div><div class="raekke" style="margin-top:8px">${x.pids.map(i => `<span class="chip" data-pid="${i}">${c.avatarHtml(i)}${esc(nv(i))}</span>`).join("")}<span style="flex:1"></span>
      ${x.ret && x.ret.lever === false ? `<button class="knap lille prim" data-o="afdoed" data-p="${x.pids[0]}">Marker som afdød</button>` : ""}${x.ret && x.ret.koen ? `<button class="knap lille" data-o="koen" data-k="M" data-p="${x.pids[0]}">Mand</button><button class="knap lille" data-o="koen" data-k="K" data-p="${x.pids[0]}">Kvinde</button>` : ""}
      <button class="knap lille" data-o="ignorer">${S.visIgnorerede ? "Vis igen" : "Det er rigtigt"}</button></div></div>`; }); });
  return h;
}

// ======================================================================= TAL
function soejler(l, enhed, format) { const m = Math.max(1, ...l.map(x => x[1])); return `<div class="soejler">${l.map(([t, n, mere]) => `<div class="frem"><span title="${esc(t)}">${esc(t)}</span><i><b style="width:${n / m * 100}%"></b></i><em>${format ? format(n) : n}${enhed || ""}${mere ? ` <small>${mere}</small>` : ""}</em></div>`).join("")}</div>`; }
function statistikHtml() {
  const s = v().statistik(), stor = t => t.charAt(0).toUpperCase() + t.slice(1), pers = (l, f) => l.map(([n, i]) => linje(i, f(n, i))).join(""), aa = n => Math.round(n) + " år";
  const boks = (t, h) => `<div class="kort"><h3 style="margin-top:0">${t}</h3>${h}</div>`;
  return `<h2>Slægten i tal</h2><div class="nogletal">${[[s.antal, "personer"], [s.levende, "lever"], [s.kilder, "kilder"], [Math.round(s.medKilde / s.antal * 100) + " %", "har en kilde"], [s.tidligst.length ? s.tidligst[0][0] : "–", "ældste fødselsår"], [s.levealder ? aa(s.levealder) : "–", "gennemsnitligt levet"]].map(([a, b]) => `<div><b>${a}</b><span>${b}</span></div>`).join("")}</div>
    <div class="toSpalter">
    ${s.fornavneM.length ? boks("Mændenes fornavne", soejler(s.fornavneM)) : ""}${s.fornavneK.length ? boks("Kvindernes fornavne", soejler(s.fornavneK)) : ""}
    ${s.efternavne.length ? boks("Efternavne", soejler(s.efternavne)) : ""}${s.steder.length ? boks("Her blev de født", soejler(s.steder)) : ""}
    ${s.erhverv.length ? boks("Det levede de af", soejler(s.erhverv.map(([a, b]) => [stor(a), b]))) : ""}${boks("Født i måneden", soejler(s.maaneder.map((n, i) => [stor(V.MDR[i]), n])))}
    ${s.levealderPeriode.length ? boks("Så gamle blev de", `<p class="muted">Efter hvornår de blev født. Tallet i parentes er, hvor mange der er kendt.</p>` + soejler(s.levealderPeriode.map(([a, n, k]) => [a + "–" + (a + 49), n, "(" + k + ")"]), " år", n => Math.round(n)) + `<p class="muted">Dem, der blev mindst 15 år, levede i snit ${s.levealderVoksne ? aa(s.levealderVoksne) : "–"} (${s.voksneAntal} personer).</p>`) : ""}
    ${boks("Første barn", `<p style="margin:4px 0">Kvinderne var i snit <b>${s.foersteBarn.K[0] ? aa(s.foersteBarn.K[0]) : "–"}</b> <span class="muted">(${s.foersteBarn.K[1]} kvinder)</span></p><p style="margin:4px 0">Mændene var i snit <b>${s.foersteBarn.M[0] ? aa(s.foersteBarn.M[0]) : "–"}</b> <span class="muted">(${s.foersteBarn.M[1]} mænd)</span></p><p class="muted">Regnet ud fra det ældste kendte barn.</p>`)}
    ${s.aeldste.length ? boks("Blev ældst", pers(s.aeldste, (n, i) => n + " år · " + esc(c.aarTekst(P()[i])))) : ""}${s.stoersteFamilier.length ? boks("Største børneflokke", pers(s.stoersteFamilier, n => n + " kendte børn")) : ""}
    ${s.tidligst.length ? boks("Længst tilbage", pers(s.tidligst, n => "født " + n)) : ""}</div>`;
}

// ======================================================================= SLÆGTSKAB
function slaegtDialog(a, b) {
  const s = v().slaegtskab(a, b), K = v();
  const vaelg = (hvem, t) => `<button class="knap" data-vs="${hvem}" style="flex:1;min-width:0;justify-content:flex-start;overflow:hidden">${c.avatarHtml(hvem === "a" ? a : b).replace('class="avatar', 'class="avatar mini')}<span style="overflow:hidden;text-overflow:ellipsis">${esc(t)}</span></button>`;
  let h = `<h2 style="font-size:19px;margin-right:34px">🤝 Hvem er I for hinanden?</h2><div class="raekke" style="margin:12px 0;flex-wrap:nowrap">${vaelg("a", nv(a))}<button class="knap lille" data-vs="byt" title="Byt om">⇄</button>${vaelg("b", nv(b))}</div>`;
  if (!s) h += `<div class="kort">Der er ingen forbindelse mellem ${esc(nv(a))} og ${esc(nv(b))} i træet endnu.</div>`;
  else if (s.samme) h += `<div class="kort">Det er den samme person.</div>`;
  else {
    const o = K.slaegtskab(b, a);
    h += `<div class="kort" style="text-align:center"><div class="muted">${esc(nv(b))} er</div><div style="font-family:var(--serif);font-size:22px;font-weight:700">${esc(lille(s.tekst))}</div>${s.vejOrd ? `<div class="muted">${esc(s.vejOrd)}</div>` : ""}${o ? `<div class="muted" style="margin-top:8px">og ${esc(nv(a))} er ${esc(lille(o.tekst))}</div>` : ""}</div>
      ${s.faelles.length ? `<h3>${esc(s.faellesOrd || "Fælles forældre")}</h3><div>${s.faelles.map(i => `<span class="chip" data-pid="${i}">${c.avatarHtml(i)}${esc(nv(i))}</span>`).join("")}</div>` : ""}
      <h3>Vejen imellem jer</h3><div class="vej">${[{ pid: a, ord: "" }, ...s.led].map((l, n) => `${n ? `<div class="pil">↓ ${esc(l.ord)}</div>` : ""}<div class="personlinje" data-pid="${l.pid}" style="padding:5px 8px">${c.avatarHtml(l.pid)}<div><div class="navn">${esc(nv(l.pid))}</div><div class="muted">${esc(c.aarTekst(P()[l.pid]))}</div></div></div>`).join("")}</div>`;
  }
  c.aabnDialog(h); const B = $("dialogBoks");
  B.querySelectorAll("[data-vs]").forEach(x => x.onclick = () => { const k = x.dataset.vs; if (k === "byt") return slaegtDialog(b, a); c.vaelgPerson(k === "a" ? "Hvem er den ene?" : "Hvem er den anden?", p => k === "a" ? slaegtDialog(p, b) : slaegtDialog(a, p)); });
  B.querySelectorAll("[data-pid]").forEach(x => x.onclick = () => { c.lukDialog(); c.aabnPanel(x.dataset.pid); });
}
const lille = s => /^(Din|Dit|Gift|Partner|Søn|Datter|Barn|Bror|Søster|Fætter|Kusine|Grand|Fjern|Old|Tip|Søskende)/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s;
function vaelgToSlaegt() { const m = mig(); const videre = a => c.vaelgPerson("Hvem er " + (a === m ? "du" : nv(a)) + " i familie med?", b => slaegtDialog(a, b)); if (m) videre(m); else c.vaelgPerson("Hvem er den ene?", videre); }

// ======================================================================= PERSONPANELET
let danmark = ls.get("st_danmark", false);
function slaegtLinje(pid) { const m = mig(); if (!m || pid === m) return ""; const s = v().slaegtskab(m, pid); return s && s.tekst ? `<button class="slaegtskab" data-m="slaegt">${esc(s.tekst)} ›</button>` : ""; }
function livsforloeb(pid) {
  const l = v().tidslinje(pid, { danmark }); if (!l.length) return "";
  const usikkert = l.filter(x => !x.aar), resten = l.filter(x => x.aar);
  const rk = x => `<div class="tl ${x.type}"><span class="aar">${x.aar || ""}</span><span class="ik">${x.ik}</span><div>${x.url ? `<a href="${c.hr(x.url)}" target="_blank" rel="noopener">${esc(x.tekst)}</a>` : x.pid ? `<a href="#" class="ren" data-mpid="${x.pid}">${esc(x.tekst)}</a>` : `<b>${esc(x.tekst)}</b>`}
    <span class="muted">${esc([x.type === "danmark" ? "" : /^\d{4}$/.test(String((x.h || {}).dato || "")) ? "" : c.datoTekst((x.h || {}).dato), (x.h || {}).sted ? V.iSted(x.h.sted) : "", x.alderOrd].filter(Boolean).join(" · "))}</span></div></div>`;
  return `<h3 class="raekke" style="justify-content:space-between">Livsforløb <button class="knap lille" data-m="danmark">${danmark ? "Skjul Danmarkshistorien" : "🇩🇰 Vis Danmarkshistorien"}</button></h3><div class="tidslinje">${[...resten, ...usikkert].map(rk).join("")}</div>`;
}
function bindPanel(pn, pid) {
  pn.querySelectorAll("[data-m]").forEach(b => b.onclick = () => { const h = b.dataset.m; if (h === "slaegt") slaegtDialog(mig(), pid); else if (h === "historie") historieDialog(pid); else if (h === "danmark") { danmark = !danmark; ls.set("st_danmark", danmark); const y = pn.scrollTop; c.visPanel(pid); pn.scrollTop = y; } });
  pn.querySelectorAll("[data-mpid]").forEach(a => a.onclick = e => { e.preventDefault(); c.aabnPanel(a.dataset.mpid); });
}
let taler = false;
function stopTale() { try { speechSynthesis.cancel(); } catch (e) {} taler = false; }
function historieDialog(pid) {
  const p = P()[pid], A = v().historie(pid);
  c.aabnDialog(`<h2 style="font-size:20px;margin-right:34px">📖 ${esc(nv(pid))}</h2><div class="muted">${esc(c.aarTekst(p))}</div><div class="historie">${A.map(t => `<p>${esc(t)}</p>`).join("")}${p.noter ? `<p class="muted" style="font-size:13px;margin-bottom:2px">Fra noterne</p><p style="white-space:pre-wrap">${esc(p.noter)}</p>` : ""}</div>
    <p class="muted">Skrevet ud fra det, der står i træet. Der er ikke digtet noget til.</p><div class="knapper">${"speechSynthesis" in window ? '<button class="knap" id="hLaes">🔊 Læs op</button>' : ""}<button class="knap" id="hKopi">📋 Kopiér</button><button class="knap prim" id="hBog">📖 Lav en slægtsbog</button></div>`);
  $("dLuk").onclick = () => { stopTale(); c.lukDialog(); };
  if ($("hLaes")) $("hLaes").onclick = e => { if (taler) { stopTale(); e.target.textContent = "🔊 Læs op"; return; } const u = new SpeechSynthesisUtterance([...A, p.noter || ""].join(" ")); u.lang = "da-DK"; const st = speechSynthesis.getVoices().find(x => /^da/i.test(x.lang)); if (st) u.voice = st; u.onend = () => { taler = false; if ($("hLaes")) $("hLaes").textContent = "🔊 Læs op"; }; speechSynthesis.cancel(); speechSynthesis.speak(u); taler = true; e.target.textContent = "⏹ Stop"; };
  $("hKopi").onclick = async () => { try { await navigator.clipboard.writeText(nv(pid) + "\n\n" + A.join("\n\n") + (p.noter ? "\n\n" + p.noter : "")); toast("Kopieret"); } catch (e) { toast("Kunne ikke kopiere"); } };
  $("hBog").onclick = () => { stopTale(); S.bog.pid = pid; c.lukDialog(); c.lukPanel(); c.gaaTil("#overblik/bog"); };
}

// ======================================================================= VIFTEN
const SERIF = "Georgia,'Iowan Old Style',serif";
const GREN = { ff: ["#2f6b47", 148, 38], fm: ["#a9731a", 38, 62], mf: ["#3c63a8", 216, 47], mm: ["#a33f63", 338, 44] };
function vifte(rod, lag, gens, forPrint) { // returnerer rammen
  const G = Math.min(8, gens), SPAN = G <= 2 ? 200 : G <= 4 ? 236 : 262, r0 = 74, br = g => g <= 1 ? 84 : g <= 3 ? 92 : g === 4 ? 104 : g === 5 ? 138 : 128;
  const R = [r0]; for (let g = 1; g <= G; g++) R.push(R[g - 1] + br(g)); const K = v(), rad = a => a * Math.PI / 180, pk = (r, a) => [r * Math.sin(rad(a)), -r * Math.cos(rad(a))], f = n => n.toFixed(1);
  const id = "vf" + (forPrint ? "p" : ""), defs = el("defs", {}, lag); let nr = 0;
  const bue = (a0, a1, i, y) => { const [x1, y1] = pk(y, a0), [x2, y2] = pk(y, a1), [x3, y3] = pk(i, a1), [x4, y4] = pk(i, a0), st = a1 - a0 > 180 ? 1 : 0; return `M${f(x1)},${f(y1)}A${f(y)},${f(y)} 0 ${st} 1 ${f(x2)},${f(y2)}L${f(x3)},${f(y3)}A${f(i)},${f(i)} 0 ${st} 0 ${f(x4)},${f(y4)}Z`; };
  const bredde = (t, px) => t.length * px * 0.53; const kort = (t, w, px) => { if (bredde(t, px) <= w) return t; const n = Math.max(2, Math.floor(w / px / 0.53) - 1); return t.slice(0, n).trim() + "…"; };
  function felt(pid, g, nrI, barn, rolle, gren) {
    const d = SPAN / 2 ** g, a0 = -SPAN / 2 + nrI * d, a1 = a0 + d, i = R[g - 1], y = R[g], am = (a0 + a1) / 2; const [hex, H, Sa] = GREN[gren] || ["#6c5a37", 38, 30], lys = Math.min(95, 74 + g * 2.6);
    if (!pid) { if (!barn) return; const gg = el("g", { class: "knop", "data-til": barn, "data-rolle": rolle }, lag); el("path", { d: bue(a0, a1, i, y), fill: "#fffdf7", stroke: "#d8c9a6", "stroke-width": 1, "stroke-dasharray": "4 4", opacity: .85 }, gg);
      if (!forPrint && d * Math.PI / 180 * (i + y) / 2 > 12) { const [x, yy] = pk((i + y) / 2, am); const t = el("text", { x: f(x), y: f(yy + 6), "text-anchor": "middle", "font-size": 17, "font-weight": 700, fill: "#b3a27c" }, gg); t.textContent = "+"; } return; }
    const p = P()[pid], gg = el("g", { class: "knude", "data-pid": pid }, lag); el("path", { d: bue(a0, a1, i, y), fill: `hsl(${H} ${Sa}% ${lys}%)`, stroke: "#fffdf7", "stroke-width": 2, class: "ramme" }, gg);
    const ti = el("title", {}, gg); ti.textContent = nv(pid) + " " + c.aarTekst(p); const fn = (p.fornavn || "").trim(), en = (p.efternavn || "").trim(), aa = c.aarTekst(p).replace(/ /g, "\u00a0"), buelgd = rad(d) * (i + y) / 2;
    if (g <= 4) { // teksten følger buen
      const px = g <= 2 ? 15 : g === 3 ? 13.5 : 12, w = buelgd - 14, vend = Math.abs(am) > 100; let L = bredde(fn + " " + en, px) <= w ? [fn + " " + en] : [fn, en]; if (L[0] && bredde(L[0], px) > w && L[0].includes(" ")) { const o = L[0].split(" "), m = Math.ceil(o.length / 2); L = [o.slice(0, m).join(" "), o.slice(m).join(" "), ...L.slice(1)]; }
      L = L.filter(Boolean).slice(0, 3).map(t => [t, px, 700, "#2c2a25"]); if (aa) L.push([aa, px - 2.5, 400, "#5f5747"]); const hgt = px + 3.5, midt = (i + y) / 2;
      L.forEach(([t, s, fed, farve], n) => { const off = (L.length - 1) / 2 - n, r = midt + (vend ? -off : off) * hgt - (vend ? -s * 0.35 : s * 0.35), pid2 = id + (nr++); const [x1, y1] = pk(r, vend ? a1 : a0), [x2, y2] = pk(r, vend ? a0 : a1); el("path", { id: pid2, d: `M${f(x1)},${f(y1)}A${f(r)},${f(r)} 0 ${d > 180 ? 1 : 0} ${vend ? 0 : 1} ${f(x2)},${f(y2)}`, fill: "none" }, defs);
        const tx = el("text", { "font-size": s, "font-weight": fed, fill: farve, "text-anchor": "middle", "font-family": SERIF }, gg), tp = el("textPath", { href: "#" + pid2, startOffset: "50%" }, tx); tp.textContent = kort(t, rad(d) * r - 8, s); });
    } else { // teksten går udad
      const px = Math.max(6.5, Math.min(12, buelgd / 2.35)), w = y - i - 12, venstre = am < 0, rot = am + (venstre ? 90 : -90), [x, yy] = pk((i + y) / 2, am), to = buelgd > px * 2.3;
      const t = el("text", { transform: `translate(${f(x)},${f(yy)}) rotate(${f(rot)})`, "text-anchor": "middle", "font-family": SERIF, "font-size": px, fill: "#2c2a25" }, gg); const a = el("tspan", { x: 0, dy: to ? -px * 0.15 : px * 0.35, "font-weight": 700 }, t); a.textContent = kort(fn + " " + en, w, px); if (to && aa) { const b = el("tspan", { x: 0, dy: px * 1.1, "font-size": px * 0.86, fill: "#5f5747" }, t); b.textContent = aa; } }
    void hex;
  }
  let raekke = [rod]; for (let g = 1; g <= G; g++) { const n = []; raekke.forEach((b, k) => { const [far, mor] = b ? K.farMor(b) : [null, null]; [[far, "far"], [mor, "mor"]].forEach(([x, rolle], j) => { const nrI = k * 2 + j, q = g === 1 ? (j ? "mf" : "ff") : ["ff", "fm", "mf", "mm"][Math.floor(nrI / 2 ** (g - 2))]; felt(x, g, nrI, b, rolle, q); n.push(x); }); }); raekke = n; }
  const p = P()[rod], gg = el("g", { class: "knude", "data-pid": rod }, lag); el("circle", { r: r0 - 5, fill: "#fffdf7", stroke: "#c8963e", "stroke-width": 4, class: "ramme" }, gg); const url = c.fotoUrl(rod), fn = (p.fornavn || nv(rod)).split(" ")[0];
  if (url) { const cp = el("clipPath", { id: id + "c" }, defs); el("circle", { cy: -12, r: 34 }, cp); el("image", { x: -34, y: -46, width: 68, height: 68, href: url, "clip-path": `url(#${id}c)`, preserveAspectRatio: "xMidYMid slice" }, gg); }
  [[fn, url ? 38 : -4, 17, 700], [p.efternavn || "", url ? 52 : 16, 12.5, 700], [c.aarTekst(p), url ? 0 : 34, 11, 400]].forEach(([t, y, s, w]) => { if (!t || (url && s === 11)) return; const e = el("text", { y, "text-anchor": "middle", "font-size": s, "font-weight": w, fill: "#2c2a25", "font-family": SERIF }, gg); e.textContent = kort(t, 118, s); });
  const Y = R[G], bund = Math.max(r0, -Y * Math.cos(rad(SPAN / 2))); return { minX: -Y - 12, maxX: Y + 12, minY: -Y - 12, maxY: bund + 16 };
}

// ======================================================================= SLÆGTSBOGEN
function bogHtml() {
  const b = S.bog; if (!P()[b.pid]) b.pid = mig() || Object.keys(P())[0]; const K = v(), A = K.aner(b.pid), lag = {}; A.forEach((x, i) => { if (x.d <= b.gen) (lag[x.d] = lag[x.d] || []).push(i); });
  const ordn = (i) => { const s = K.slaegtskab(b.pid, i); return s ? (s.vejOrd || s.tekst) : ""; };
  const person = i => { const p = P()[i], foto = p.foto ? c.fotoUrl(i) || "" : null, k = (p.kilder || []).filter(x => x.navn); return `<article class="bogperson">${foto !== null ? `<img data-foto="${i}" ${foto ? `src="${foto}"` : 'style="display:none"'} alt="">` : ""}<h3>${esc(nv(i))} <span class="muted">${esc(c.aarTekst(p))}</span></h3>${i !== b.pid ? `<div class="rolle">${esc(ordn(i).charAt(0).toUpperCase() + ordn(i).slice(1))}</div>` : ""}${K.historie(i).map(t => `<p>${esc(t)}</p>`).join("")}${p.noter ? `<p class="bognote">${esc(p.noter)}</p>` : ""}${b.kilder && k.length ? `<p class="bogkilder">Kilder: ${k.map(x => esc(x.navn)).join(" · ")}</p>` : ""}</article>`; };
  const antal = Object.values(lag).reduce((s, l) => s + l.length, 0), navn = nv(b.pid);
  const kap = Object.entries(lag).map(([d, l]) => `<section class="kapitel"><h2>${+d === 0 ? esc(navn) : esc(K.aneFlertal(+d).charAt(0).toUpperCase() + K.aneFlertal(+d).slice(1))}</h2>${l.map(person).join("")}</section>`).join("");
  return `<div class="ikkePrint"><div class="raekke" style="justify-content:space-between"><h2>Slægtsbog</h2><button class="knap prim" data-o="print">🖨 Udskriv eller gem som PDF</button></div>
      <p class="muted">En bog om aner, skrevet ud fra træet. Den bliver nyere, hver gang du finder noget.</p>
      <div class="raekke" style="margin:8px 0 14px"><button class="knap" data-o="bogPerson">⭐ ${esc(navn)}</button><label class="genvalg">Generationer <input type="range" id="bGen" min="1" max="9" value="${b.gen}"><span id="bGenT">${b.gen}</span></label><label class="tjek" style="padding:0"><input type="checkbox" id="bVifte" ${b.vifte ? "checked" : ""}> Viftetavle</label><label class="tjek" style="padding:0"><input type="checkbox" id="bKilder" ${b.kilder ? "checked" : ""}> Kilder</label></div></div>
    <div class="bog"><header class="forside"><div class="ornament">❦</div><h1>${esc(navn)}</h1><p>Aner i ${Math.max(...Object.keys(lag).map(Number))} generationer · ${antal} personer</p><p class="muted">${new Date().getDate()}. ${V.MDR[new Date().getMonth()]} ${new Date().getFullYear()}</p></header>
      ${b.vifte ? '<div class="bogvifte"><svg id="bogVifte" xmlns="http://www.w3.org/2000/svg"></svg></div>' : ""}${kap}</div>`;
}

// ======================================================================= KORTET
let kort = null, lagM = null, lagV = null, stedData = null, kortTid = null;
function kortHtml() {
  return `<div class="kortramme"><div id="lkort"></div><div class="kortinfo" id="kInfo">Finder stederne …</div>
    <div class="kortstyr"><label class="tjek" style="padding:0"><input type="checkbox" id="kVej" ${S.kortVej ? "checked" : ""}> Vis hvordan mine aner flyttede</label><div class="raekke" style="flex-wrap:nowrap;gap:10px"><button class="knap lille" id="kSpil" title="Afspil">▶</button><input type="range" id="kAar" style="flex:1;accent-color:var(--skov2);padding:0"><b id="kAarT" style="min-width:64px;text-align:right"></b></div></div></div>`;
}
function hentFil(tag, attr) { return new Promise((ok, nej) => { const e = document.createElement(tag); Object.assign(e, attr); e.onload = ok; e.onerror = () => nej(new Error("Kortet kunne ikke hentes")); document.head.appendChild(e); }); }
async function startKort() {
  try {
    if (!window.L) { await Promise.all([hentFil("link", { rel: "stylesheet", href: "leaflet/leaflet.css" }), hentFil("script", { src: "leaflet/leaflet.js" })]); }
    if (!$("lkort")) return; if (kort) { kort.remove(); kort = null; }
    kort = L.map("lkort", { zoomControl: false, attributionControl: true }).setView([55.6, 10.6], 7); L.control.zoom({ position: "topright", zoomInTitle: "Zoom ind", zoomOutTitle: "Zoom ud" }).addTo(kort); kort.attributionControl.setPrefix("");
    L.tileLayer("https://basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", { maxZoom: 18, attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> © <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>' }).addTo(kort);
    lagV = L.layerGroup().addTo(kort); lagM = L.layerGroup().addTo(kort); stedData = null; await hentSteder(true);
  } catch (e) { if ($("kInfo")) $("kInfo").textContent = e.login ? "Log ind for at se kortet" : e.message; }
}
async function hentSteder(foerste) {
  clearTimeout(kortTid); if (!$("lkort")) return; let j;
  if (foerste) j = await post("/steder", {}); else { const r = await api(API + "/steder"); j = await r.json(); }
  if (!$("lkort")) return; const ny = !stedData; stedData = j; aarSpand(ny); tegnKort(ny || (j.koerer && !S.kortRoert));
  const uk = j.steder.filter(s => s.slaaet_op && s.lat === null); $("kInfo").innerHTML = j.koerer ? `<span class="spinner" style="display:inline-block;vertical-align:-4px;width:14px;height:14px"></span> Finder stederne på kortet. ${j.mangler} mangler` : j.fejl ? esc(j.fejl) + ". Prøv igen senere" : `${j.steder.filter(s => s.lat !== null).length} steder${uk.length ? ` · <a href="#" id="kUk">${uk.length} blev ikke fundet</a>` : ""}`;
  if ($("kUk")) $("kUk").onclick = e => { e.preventDefault(); c.aabnDialog(`<h2 style="font-size:19px;margin-right:34px">Ikke fundet på kortet</h2><p class="muted">Gårde og huse, der ikke findes mere, eller navne, der staves anderledes i dag. Åbn personen, og skriv sognet efter et komma, fx »Kløv, Hunstrup«.</p>${uk.map(s => `<div class="kort"><b>${esc(stedNavn(s))}</b><div>${[...new Set(s.p.map(x => x[0]))].slice(0, 6).map(i => `<span class="chip" data-pid="${i}">${c.avatarHtml(i)}${esc(nv(i))}</span>`).join("")}</div></div>`).join("")}`); $("dialogBoks").querySelectorAll("[data-pid]").forEach(x => x.onclick = () => { c.lukDialog(); c.aabnPanel(x.dataset.pid); }); };
  if (j.koerer) kortTid = setTimeout(() => hentSteder().catch(() => {}), 4000);
}
const HAENDT = { foedt: "Født", doebt: "Døbt", doed: "Død", begravet: "Begravet", gift: "Gift" };
function stedNavn(s) { const [i, h] = s.p[0], p = P()[i] || {}; if (h !== "gift" && p[h] && p[h].sted) return p[h].sted; return s.n.replace(/(^|[ ,])([a-zæøåö])/g, (m, a, b) => a + b.toUpperCase()); }
function haendAar(i, h) { const p = P()[i] || {}; if (h === "gift") return null; return V.aarAf(p[h]) || (h === "doebt" ? V.aarAf(p.foedt) : null); }
function aarSpand(ny) { const a = stedData.steder.flatMap(s => s.p.map(([i, h]) => haendAar(i, h))).filter(Boolean), r = $("kAar"); if (!a.length || !r) return; const lo = Math.floor(Math.min(...a) / 10) * 10, hi = Math.ceil(Math.max(...a) / 10) * 10; r.min = lo; r.max = hi + 10; r.step = 10; if (ny && S.kortAar === null) r.value = hi + 10; else if (S.kortAar !== null) r.value = S.kortAar; }
function tegnKort(tilpas) {
  if (!kort || !stedData) return; lagM.clearLayers(); lagV.clearLayers(); const r = $("kAar"), alle = +r.value >= +r.max, til = alle ? 9999 : +r.value; $("kAarT").textContent = alle ? "Alle år" : "til " + til; const pkt = [], hvor = {};
  stedData.steder.forEach(s => { if (s.lat === null) return; const l = s.p.filter(([i, h]) => { const a = haendAar(i, h); return alle || (a && a <= til); }); s.p.forEach(([i, h]) => { if (h === "foedt" || (h === "doebt" && !hvor[i])) hvor[i] = s; }); if (!l.length) return; pkt.push([s.lat, s.lon]);
    const n = new Set(l.map(x => x[0])).size, st = Math.min(54, 22 + Math.sqrt(n) * 6); L.marker([s.lat, s.lon], { icon: L.divIcon({ className: "", iconSize: [st, st], html: `<div class="stedknap${s.omtrent ? " omtrent" : ""}" style="width:${st}px;height:${st}px">${n}</div>` }), title: stedNavn(s), riseOnHover: true, keyboard: true }).on("click", () => stedDialog(s, l)).addTo(lagM); });
  const m = mig(); if (S.kortVej && m) { const A = v().aner(m), GF = ["#2f6b47", "#a9731a", "#3c63a8", "#a33f63"]; A.forEach((x, i) => { const s = hvor[i]; if (!s || s.lat === null) return; let k = x.vej.length - 2; while (k >= 0 && !(hvor[x.vej[k]] && hvor[x.vej[k]].lat !== null)) k--; if (k < 0) return; const b = hvor[x.vej[k]]; if (b === s) return; const a = haendAar(x.vej[k], "foedt") || haendAar(x.vej[k], "doebt"); if (!alle && !(a && a <= til)) return;
      const [f1, m1] = v().farMor(m), side = x.vej[1] === f1 ? 0 : 1, bf = x.vej[2] ? v().farMor(x.vej[1])[0] === x.vej[2] ? 0 : 1 : 0; void m1; L.polyline(kurve([s.lat, s.lon], [b.lat, b.lon]), { color: GF[side * 2 + bf], weight: 2.5, opacity: .75, interactive: false }).addTo(lagV); }); }
  if (tilpas && pkt.length) { const dk = pkt.filter(p => p[0] > 54.4 && p[0] < 58 && p[1] > 7.8 && p[1] < 13.2); kort.fitBounds(L.latLngBounds(dk.length ? dk : pkt).pad(.08), { maxZoom: 11, animate: false }); }
}
function kurve(a, b) { const u = [], dx = b[0] - a[0], dy = b[1] - a[1], m = [(a[0] + b[0]) / 2 - dy * .12, (a[1] + b[1]) / 2 + dx * .22]; for (let t = 0; t <= 1.001; t += .05) u.push([(1 - t) ** 2 * a[0] + 2 * t * (1 - t) * m[0] + t * t * b[0], (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * m[1] + t * t * b[1]]); return u; }
function stedDialog(s, l) {
  const sort = l.slice().sort((a, b) => (haendAar(...a) || 9999) - (haendAar(...b) || 9999));
  c.aabnDialog(`<h2 style="font-size:20px;margin-right:34px">📍 ${esc(stedNavn(s))}</h2>${s.omtrent ? '<p class="muted">Stedet findes ikke på kortet i dag, så her er sognet vist.</p>' : ""}${sort.map(([i, h]) => linje(i, esc(HAENDT[h] + (haendAar(i, h) ? " " + haendAar(i, h) : "")))).join("")}
    ${s.kand.length || s.rettet ? `<h3>Er det et andet ${esc(stedNavn(s).split(",")[0])}?</h3><p class="muted">Flere steder har det navn. Stamtræ har valgt det, der ligger nærmest familiens andre steder.</p>${s.kand.map((k, n) => `<button class="knap ${Math.abs(k[0] - s.lat) < .001 && Math.abs(k[1] - s.lon) < .001 ? "prim" : ""}" data-kand="${n}" style="width:100%;margin:3px 0;white-space:normal;text-align:left;font-weight:500">${esc(k[2])}</button>`).join("")}` : ""}`);
  const B = $("dialogBoks"); B.querySelectorAll("[data-pid]").forEach(x => x.onclick = () => { c.lukDialog(); c.aabnPanel(x.dataset.pid); });
  B.querySelectorAll("[data-kand]").forEach(x => x.onclick = async () => { const k = s.kand[+x.dataset.kand]; try { stedData = await post("/steder", { sted: s.n, lat: k[0], lon: k[1] }); c.lukDialog(); tegnKort(false); kort.panTo([k[0], k[1]]); toast("Flyttet"); } catch (e) { toast(e.message); } });
}

// ======================================================================= KNAPPER
let spil = null;
function bind(m) {
  m.querySelectorAll("[data-of]").forEach(b => b.onclick = () => c.gaaTil("#overblik" + (b.dataset.of ? "/" + b.dataset.of : "")));
  const af = m.querySelector("#oFaner .aktiv"); if (af) af.scrollIntoView({ block: "nearest", inline: "center" });
  m.querySelectorAll(".chip[data-pid], a[data-pid]").forEach(b => b.onclick = e => { e.preventDefault(); c.aabnPanel(b.dataset.pid); });
  m.querySelectorAll("#oDage button").forEach(b => b.onclick = () => { S.alleDage = b.dataset.v; c.render(false); });
  m.querySelectorAll("[data-o]").forEach(b => b.onclick = async () => { const h = b.dataset.o;
    if (h === "slaegt") vaelgToSlaegt(); else if (h === "alleSkridt") { S.alleSkridt = !S.alleSkridt; c.render(false); } else if (h === "visIgn") { S.visIgnorerede = !S.visIgnorerede; c.render(true); }
    else if (h === "print") window.print(); else if (h === "bogPerson") c.vaelgPerson("Hvem skal bogen handle om?", p => { S.bog.pid = p; gemBog(); c.render(true); });
    else { b.disabled = true; try { if (h === "ignorer") await post("/indstillinger", { ignorer: b.closest("[data-tid]").dataset.tid, fjern: S.visIgnorerede }); else if (h === "afdoed") await post("/person", { id: b.dataset.p, data: { lever: false } }); else if (h === "koen") await post("/person", { id: b.dataset.p, data: { koen: b.dataset.k } }); await c.opdater(true); toast("Gemt"); } catch (e) { b.disabled = false; toast(e.message); } } });
  const gemBog = () => ls.set("st_bog", S.bog), g = $("bGen"); if (g) { g.oninput = () => $("bGenT").textContent = g.value; g.onchange = () => { S.bog.gen = +g.value; gemBog(); c.render(false); }; $("bVifte").onchange = e => { S.bog.vifte = e.target.checked; gemBog(); c.render(false); }; $("bKilder").onchange = e => { S.bog.kilder = e.target.checked; gemBog(); c.render(false); }; }
  const bv = $("bogVifte"); if (bv) { const r = vifte(S.bog.pid, bv, Math.min(6, S.bog.gen), true); bv.setAttribute("viewBox", `${r.minX} ${r.minY} ${r.maxX - r.minX} ${r.maxY - r.minY}`); }
  clearInterval(spil); spil = null;
  if ($("lkort")) { $("kAar").oninput = () => { S.kortAar = +$("kAar").value >= +$("kAar").max ? null : +$("kAar").value; tegnKort(false); }; $("kVej").onchange = e => { S.kortVej = e.target.checked; tegnKort(false); };
    $("kSpil").onclick = () => { const r = $("kAar"); if (spil) { clearInterval(spil); spil = null; $("kSpil").textContent = "▶"; return; } if (+r.value >= +r.max) r.value = r.min; $("kSpil").textContent = "⏸"; spil = setInterval(() => { if (!$("kAar")) { clearInterval(spil); return; } r.value = +r.value + 10; $("kAar").oninput(); if (+r.value >= +r.max) { clearInterval(spil); spil = null; $("kSpil").textContent = "▶"; } }, 700); };
    startKort(); }
}
function forlad() { clearTimeout(kortTid); clearInterval(spil); spil = null; if (kort) { kort.remove(); kort = null; } }
const erKort = () => fane === "kort" && !!$("lkort");

return { visOverblik, bind, forlad, erKort, slaegtLinje, livsforloeb, bindPanel, vifte, slaegtDialog, tjekAntal: () => tjekListe().filter(x => x.alvor === "fejl").length };
};
})();
