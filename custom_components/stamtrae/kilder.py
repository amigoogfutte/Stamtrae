"""Udforsk slægtssider og arkiver.

Personkilder (kan være samme person, og har slægt der kan hentes): WikiTree og Wikidata.
Folketællinger som brugeren selv har lagt ind (se folketaelling.py).
Omtaler (en tekst der nævner personen): gamle danske aviser (Mediestream), Wikipedia og Lex.

For hver person i træet (kun afdøde) ledes der efter samme person. Et fund bliver et forslag ("er det samme person?").
Når et fund er godkendt, hentes personens forældre, partnere og børn derfra, og fra WikiTree også hele grenen af aner.
Intet kommer ind i træet uden at nogen har godkendt det.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import sqlite3
import time
from collections.abc import Awaitable, Callable
from datetime import date
from urllib.parse import quote

import aiohttp

from .const import (AVISER_API, AVISER_SIDE, GENTJEK_DAGE, GREN_GENERATIONER, LEX_API, MAKS_OPSLAG_PR_KOERSEL, SLAEGT_GENTJEK_DAGE, USER_AGENT, WIKIDATA_API,
                    WIKIPEDIA_API, WIKITREE_API, WIKITREE_APP_ID)
from .data import Trae
from .folketaelling import Folketaellinger
from .hjaelp import aar, alder_passer_ikke, almindeligt_navn, genkend, ikke_samme, kilden_tvivler, navn_lighed, norm_dato, norm_navn, score_match, sted_ord, varianter

_LOGGER = logging.getLogger(__name__)

# De kilder programmet selv søger i. Rækkefølgen er også rækkefølgen i appen.
KILDER = {
    "folketaelling": {"navn": "Folketællinger", "slags": "lokal", "tekst": "dem du selv har lagt ind"},
    "wikitree": {"navn": "WikiTree", "slags": "person", "tekst": "gratis fællestræ, også med almindelige danske familier"},
    "wikidata": {"navn": "Wikidata", "slags": "person", "tekst": "kendte personer, adel, præster og kongehuse"},
    "aviser": {"navn": "Gamle aviser", "slags": "omtale", "tekst": "danske aviser, der er over 140 år gamle, fra Det Kgl. Bibliotek"},
    "wikipedia": {"navn": "Wikipedia", "slags": "omtale", "tekst": "omtaler på dansk Wikipedia"},
    "lex": {"navn": "Lex", "slags": "omtale", "tekst": "Danmarks Nationalleksikon og Dansk Biografisk Leksikon"},
}
FEJL = (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError, AttributeError, sqlite3.Error)

WT_FELTER = "Id,Name,FirstName,MiddleName,LastNameAtBirth,LastNameCurrent,LastNameOther,RealName,Gender,BirthDate,DeathDate,BirthLocation,DeathLocation,Father,Mother,PhotoData,IsLiving,Privacy"


# Wikipedia og Wikidata deler kvote, så de deler også fart
FAELLES_KVOTE = {"wikipedia": "wikimedia", "wikidata": "wikimedia"}


class IkkeData(ValueError):
    """Siden svarede, men ikke med data (fx en besked om at vente eller en vedligeholdelsesside)."""


class Opslag:
    """HTTP med høflig fart og tæller. Beder en side om en pause (429/503), ventes der så længe, den siger, og så prøves der én gang til."""

    def __init__(self, session: aiohttp.ClientSession, mellemrum: float = 1.0, maks_pause: float = 8) -> None:
        self.s = session
        self.mellemrum = mellemrum
        self.maks_pause = maks_pause
        self.antal = 0
        self.pr_side: dict[str, int] = {}
        self._naeste: dict[str, float] = {}

    async def json(self, url: str, params, side: str):
        kvote = FAELLES_KVOTE.get(side, side)
        for forsoeg in (1, 2):
            nu = time.monotonic()
            start = max(nu, self._naeste.get(kvote, 0))
            self._naeste[kvote] = start + self.mellemrum
            if start > nu:
                await asyncio.sleep(start - nu)
            self.antal += 1
            self.pr_side[side] = self.pr_side.get(side, 0) + 1
            async with self.s.get(url, params=params, headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                                  timeout=aiohttp.ClientTimeout(total=30)) as r:
                if r.status in (429, 503) and forsoeg == 1:
                    v = r.headers.get("Retry-After", "")
                    pause = float(v) if v.isdigit() else 5.0
                    if pause <= self.maks_pause:
                        self._naeste[kvote] = time.monotonic() + pause + 0.5
                        continue
                r.raise_for_status()
                tekst = (await r.text(errors="replace")).strip()
                try:
                    return json.loads(tekst, strict=False)  # et tomt svar er en fejl på siden, ikke det samme som »intet fundet«
                except ValueError:
                    if forsoeg == 1:  # prøv én gang til efter en pause
                        self._naeste[kvote] = time.monotonic() + min(20, self.maks_pause)
                        continue
                    raise IkkeData(f"{r.headers.get('Content-Type', '')} {len(tekst)} tegn: {_ren(tekst[:3000])[:90]!r} … {tekst[-40:]!r}") from None
        return None


# ==================================================================== WikiTree


UDEN_NAVN = {"unknown": "Ukendt", "deadborn": "Dødfødt", "stillborn": "Dødfødt", "unnamed": "Uden navn"}


def wt_til_person(p: dict) -> dict:
    fornavn = " ".join(x for x in (p.get("FirstName") or p.get("RealName") or "", p.get("MiddleName") or "") if x).strip()
    fornavn = UDEN_NAVN.get(fornavn.lower(), fornavn)
    d = {"fornavn": fornavn, "efternavn": p.get("LastNameAtBirth") or p.get("LastNameCurrent") or "",
         "koen": {"Male": "M", "Female": "K"}.get(p.get("Gender") or "", ""),
         "eksterne": {"wikitree": p.get("Name", "")}}
    andre = [x.strip() for x in [p.get("LastNameCurrent") or "", *(p.get("LastNameOther") or "").split(",")] if x.strip() and x.strip() != d["efternavn"]]
    if andre:
        d["andre"] = list(dict.fromkeys(andre))
    for felt, dato, sted in (("foedt", "BirthDate", "BirthLocation"), ("doed", "DeathDate", "DeathLocation")):
        h = {"dato": norm_dato(p.get(dato) or ""), "sted": p.get(sted) or ""}
        if h["dato"] or h["sted"]:
            d[felt] = h
    if str(p.get("IsLiving")) == "0" and "doed" not in d:
        d["lever"] = False
    foto = (p.get("PhotoData") or {}).get("url") if isinstance(p.get("PhotoData"), dict) else None
    if foto:
        d["foto_url"] = "https://www.wikitree.com" + foto if foto.startswith("/") else foto
    return d


def wt_kilde(navn: str) -> dict:
    return {"navn": "WikiTree", "id": navn, "url": f"https://www.wikitree.com/wiki/{navn}"}


async def wt_soeg(op: Opslag, besk: dict, limit: int = 10, maks_varianter: int = 4) -> list[dict]:
    """Søg med de stavemåder og efternavne der er sandsynlige. Stopper så snart et fund er meget sikkert."""
    fund: dict[str, dict] = {}
    a, d = aar((besk.get("foedt") or {}).get("dato")), aar((besk.get("doed") or {}).get("dato"))
    skoen = besk.get("skoen") if not a and not d else None
    for fornavn, efternavn in varianter(besk, maks_varianter):
        params = {"action": "searchPerson", "appId": WIKITREE_APP_ID, "FirstName": fornavn, "LastName": efternavn, "fields": WT_FELTER,
                  "limit": str(limit), "dateSpread": "20" if skoen else "3"}
        if a or skoen:
            params["BirthDate"] = f"{a or skoen}-01-01"
        if d:
            params["DeathDate"] = f"{d}-01-01"
        if besk.get("koen"):
            params["Gender"] = "Male" if besk["koen"] == "M" else "Female"
        for rolle, pre in (("far", "father"), ("mor", "mother")):
            if besk.get(rolle):
                params[pre + "FirstName"] = besk[rolle].split()[0]
        svar = await op.json(WIKITREE_API, {k: v for k, v in params.items() if v}, "wikitree")
        for m in ((svar[0].get("matches") or []) if isinstance(svar, list) and svar and isinstance(svar[0], dict) else []):
            if isinstance(m, dict) and m.get("Name"):
                fund.setdefault(m["Name"], m)
        if any(score_match(besk, wt_til_person(m))[0] >= 90 for m in fund.values()):
            break
    return list(fund.values())


async def wt_slaegt(op: Opslag, navn: str) -> dict:
    params = {"action": "getRelatives", "appId": WIKITREE_APP_ID, "keys": navn, "fields": WT_FELTER + ",Spouses",
              "getParents": "1", "getChildren": "1", "getSpouses": "1"}
    svar = await op.json(WIKITREE_API, params, "wikitree")
    try:
        return svar[0]["items"][0]["person"]
    except (KeyError, IndexError, TypeError):
        return {}


async def wt_gren(op: Opslag, navn: str, dybde: int = GREN_GENERATIONER) -> tuple[list[dict], list[list[str]]]:
    """Alle aner til en WikiTree-person. Returnerer (personer med id/gen/url/person, bånd [barn, rolle, forælder] med de yngste først)."""
    svar = await op.json(WIKITREE_API, {"action": "getAncestors", "appId": WIKITREE_APP_ID, "key": navn, "depth": str(dybde), "fields": WT_FELTER}, "wikitree")
    try:
        alle = [x for x in svar[0]["ancestors"] if isinstance(x, dict) and x.get("Name")]
    except (KeyError, IndexError, TypeError):
        return [], []
    paa_id = {str(x.get("Id")): x for x in alle}
    rod = next((x for x in alle if x["Name"] == navn), None)
    if rod is None:
        return [], []
    personer, baand, sete, lag, gen = [], [], {navn}, [rod], 0
    while lag:
        gen += 1
        nyt = []
        for x in lag:
            for rolle, felt in (("far", "Father"), ("mor", "Mother")):
                f = paa_id.get(str(x.get(felt) or 0))
                if not f:
                    continue
                baand.append([x["Name"], rolle, f["Name"]])
                if f["Name"] not in sete:
                    sete.add(f["Name"])
                    pers = wt_til_person(f)
                    pers.setdefault("koen", "")
                    pers["koen"] = pers["koen"] or ("M" if rolle == "far" else "K")
                    if alder_passer_ikke(pers, wt_til_person(x), rolle) or kilden_tvivler(pers):
                        baand.pop()  # grenen stopper her: det kan ikke være rigtigt
                        continue
                    personer.append({"id": f["Name"], "gen": gen, "url": wt_kilde(f["Name"])["url"], "person": pers})
                    nyt.append(f)
        lag = nyt
    return personer, baand


# ==================================================================== Wikidata

# Wikidata kender personens nummer på andre slægtssider – så kan de kobles sammen uden at gætte
WD_ANDRE = {"P2949": "wikitree", "P2600": "geni", "P2889": "familysearch"}


def _wd_vaerdier(ent: dict, egenskab: str) -> list:
    ud = []
    for c in (ent.get("claims") or {}).get(egenskab, []):
        v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if v is not None:
            ud.append(v)
    return ud


def _wd_dato(ent: dict, egenskab: str) -> str:
    for v in _wd_vaerdier(ent, egenskab):
        if isinstance(v, dict) and v.get("time"):
            m = re.match(r"[+-]?(\d{4})-(\d{2})-(\d{2})", v["time"].lstrip("+"))
            if not m:
                continue
            pr = v.get("precision", 11)
            if pr >= 11:
                return norm_dato(f"{m[1]}-{m[2]}-{m[3]}")
            if pr == 10:
                return norm_dato(f"{m[1]}-{m[2]}")
            return norm_dato(m[1])
    return ""


def _wd_ids(ent: dict, egenskab: str) -> list[str]:
    return [v["id"] for v in _wd_vaerdier(ent, egenskab) if isinstance(v, dict) and v.get("id")]


def _label(ent: dict) -> str:
    lb = ent.get("labels") or {}
    for sprog in ("da", "en", "sv", "nb", "de", "mul"):
        if sprog in lb:
            return lb[sprog]["value"]
    return next((x["value"] for x in lb.values()), "")


async def wd_hent(op: Opslag, ids: list[str]) -> dict[str, dict]:
    ud: dict[str, dict] = {}
    for i in range(0, len(ids), 40):
        svar = await op.json(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(ids[i:i + 40]), "props": "labels|claims|descriptions",
                                            "languages": "da|en|sv|nb|de|mul", "format": "json"}, "wikidata")
        ud.update((svar or {}).get("entities") or {})
    return ud


async def wd_til_personer(op: Opslag, ents: dict[str, dict]) -> dict[str, dict]:
    """Wikidata-poster → personer (stednavne slås op samlet)."""
    ents = {q: e for q, e in ents.items() if "Q5" in _wd_ids(e, "P31")}
    steder = sorted({q for e in ents.values() for p in ("P19", "P20", "P106") for q in _wd_ids(e, p)})
    navne = {k: _label(v) for k, v in (await wd_hent(op, steder)).items()} if steder else {}
    ud = {}
    for q, e in ents.items():
        hel = _label(e)
        dele = hel.split()
        d = {"fornavn": " ".join(dele[:-1]) if len(dele) > 1 else hel, "efternavn": dele[-1] if len(dele) > 1 else "",
             "koen": {"Q6581097": "M", "Q6581072": "K"}.get((_wd_ids(e, "P21") or [""])[0], ""),
             "eksterne": {"wikidata": q}, "lever": False if _wd_dato(e, "P570") else None}
        for egenskab, side in WD_ANDRE.items():
            v = next((x for x in _wd_vaerdier(e, egenskab) if isinstance(x, str)), "")
            if v:
                d["eksterne"][side] = v
        for felt, dp, sp in (("foedt", "P569", "P19"), ("doed", "P570", "P20")):
            h = {"dato": _wd_dato(e, dp), "sted": navne.get((_wd_ids(e, sp) or [""])[0], "")}
            if h["dato"] or h["sted"]:
                d[felt] = h
        erh = [navne.get(x, "") for x in _wd_ids(e, "P106")[:2]]
        if any(erh):
            d["erhverv"] = ", ".join(x for x in erh if x)
        besk = (e.get("descriptions") or {})
        d["_beskrivelse"] = (besk.get("da") or besk.get("en") or {}).get("value", "")
        billede = [v for v in _wd_vaerdier(e, "P18") if isinstance(v, str)]
        if billede:
            d["foto_url"] = "https://commons.wikimedia.org/wiki/Special:FilePath/" + billede[0].replace(" ", "_") + "?width=400"
        ud[q] = d
    return ud


def wd_kilde(q: str, titel: str = "") -> dict:
    k = {"navn": "Wikidata", "id": q, "url": f"https://www.wikidata.org/wiki/{q}"}
    if titel:
        k["titel"] = titel
    return k


async def wd_soeg(op: Opslag, besk: dict) -> dict[str, dict]:
    navn = f"{besk.get('fornavn','')} {besk.get('efternavn','')}".strip()
    if not navn:
        return {}
    svar = await op.json(WIKIDATA_API, {"action": "wbsearchentities", "search": navn, "language": "da", "uselang": "da",
                                        "type": "item", "limit": "15", "format": "json"}, "wikidata")
    ids = [x["id"] for x in (svar or {}).get("search", []) if x.get("id")]
    # fuldtekst finder også andre stavemåder og mellemnavne, men kun mennesker (Q5)
    svar = await op.json(WIKIDATA_API, {"action": "query", "list": "search", "srsearch": f"{navn} haswbstatement:P31=Q5", "srlimit": "15",
                                        "srprop": "", "format": "json"}, "wikidata")
    ids += [x["title"] for x in ((svar or {}).get("query") or {}).get("search", []) if re.fullmatch(r"Q\d+", x.get("title", ""))]
    ids = list(dict.fromkeys(ids))[:25]
    ents = await wd_hent(op, ids) if ids else {}
    a = aar((besk.get("foedt") or {}).get("dato"))
    if a:  # forkert århundrede: spar siden for at slå stederne op
        ents = {q: e for q, e in ents.items() if abs((aar(_wd_dato(e, "P569")) or a) - a) <= 5}
    return await wd_til_personer(op, ents) if ents else {}


# ==================================================================== omtaler: aviser, Wikipedia og Lex


def _ren(tekst: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", "", tekst or "")).split())


def _udsnit(tekst: str, moenster: re.Pattern, bredde: int = 170) -> tuple[str, int, int]:
    """Teksten omkring det sted hvor navnet står."""
    m = moenster.search(tekst)
    if not m:
        return "", -1, -1
    a, b = max(0, m.start() - bredde), min(len(tekst), m.end() + bredde)
    return ("… " if a else "") + tekst[a:b].strip() + (" …" if b < len(tekst) else ""), m.start(), m.end()


def _navnemoenster(besk: dict) -> re.Pattern:
    """Navnet som det kan stå i en gammel tekst (Pedersen/Petersen, aa/å, æ/ae, ekstra mellemrum og højst ét ord imellem)."""
    def ordet(o: str) -> str:
        o = re.escape(o.lower())
        for a, b in (("å", "(?:å|aa)"), ("aa", "(?:å|aa)"), ("ø", "[øöo]"), ("æ", "(?:æ|ae|ä)"), ("ch", "(?:ch|k)"), ("k", "(?:k|ch|c)"), ("ss", "ss?")):
            if a in o and "(?:" not in o:
                o = o.replace(a, b)
        return re.sub(r"^peders", "pe[dt]ers", o)
    dele = [x for x in re.split(r"[\s.]+", besk.get("fornavn", "") + " " + besk.get("efternavn", "")) if x]
    return re.compile(r"\b" + r"[\s.,]+(?:[\w.]+\s+)?".join(ordet(x) for x in dele) + r"\b", re.I)


def _omtale(besk: dict, tekst: str, basis: int) -> tuple[int, list[str], str]:
    """Vurder en tekst der nævner navnet: hvor sikkert er det personen? Returnerer (score, grunde, udsnit)."""
    udsnit, a, b = _udsnit(tekst, _navnemoenster(besk))
    if not udsnit:
        return 0, [], ""
    grunde, point = ["navnet står i teksten"], basis
    if len((besk.get("fornavn") or "").split()) > 1:
        point += 12
        grunde.append("med mellemnavn")
    naer = norm_navn(tekst[max(0, a - 400):b + 400])
    steder = sted_ord(*(besk.get("steder") or [(besk.get("foedt") or {}).get("sted", ""), (besk.get("doed") or {}).get("sted", "")]))
    ramt = next((s for s in steder if re.search(r"\b" + re.escape(s) + r"\b", naer)), None)
    if ramt:
        point += 25
        grunde.append("stedet nævnes også")
    for felt, ord_ in (("foedt", "fødselsåret"), ("doed", "dødsåret")):
        y = aar((besk.get(felt) or {}).get("dato"))
        if y and re.search(rf"\b{y}\b", tekst[max(0, a - 20):b + 60]):  # lige ved navnet, ellers er det tit en andens årstal
            point += 20
            grunde.append(f"{ord_} {y} nævnes")
    erh = norm_navn((besk.get("erhverv") or "").split(",")[0])
    if len(erh) > 3 and erh in naer:
        point += 10
        grunde.append("erhvervet passer")
    return min(88, point), grunde, udsnit


def _livsspand(besk: dict) -> tuple[int, int] | None:
    f, d = aar((besk.get("foedt") or {}).get("dato")), aar((besk.get("doed") or {}).get("dato"))
    f = f or besk.get("skoen") or (d - 75 if d else None)
    return (f, d or f + 90) if f else None


AVIS_FELTER = ("link", "recordID", "pageUUID", "timestamp", "fulltext_org", "familyId", "lplace")


def _avis_link(x: dict, navn: str) -> str:
    """Adressen på selve avissiden i Mediestream, med navnet markeret."""
    m = re.search(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", str(x.get("pageUUID") or ""))
    if m:
        return f"{AVISER_SIDE}/record/doms_aviser_page%3Auuid%3A{m[0]}/query/{quote(navn, safe='')}"
    return str(x["link"]) if re.match(r"https?://", str(x.get("link") or "")) else AVISER_SIDE


def _avis_navn(familie: str) -> str:
    """fyensstiftstidende → Fyens Stiftstidende"""
    n = re.sub(r"\d+", "", familie).strip()
    m = re.fullmatch(r"(.{3,}?)(stiftstidende|amtstidende|amtsavis|adresseavis|folketidende|folkeblad|dagblad|tidende|avis|posten)", n)
    return " ".join(d.capitalize() for d in (m.groups() if m else (n,))) or "Avis"


async def aviser_soeg(op: Opslag, besk: dict, maks: int = 5) -> list[dict]:
    """Danske aviser fra Mediestream. Kun aviser over 140 år er åbne for programmer."""
    spand, tjek = _livsspand(besk), besk.get("tjek")
    if not besk.get("fornavn") or not besk.get("efternavn") or not spand:
        return []
    fra, til = spand[0] + 15, min(spand[1] + 2, date.today().year - 141)
    if fra > til:
        return []
    navn = f"{besk['fornavn']} {besk['efternavn']}".replace('"', "")
    steder = [s for s in (re.split(r"[ ,]+", x.strip())[0] for x in besk.get("steder") or [] if x.strip()) if len(s) > 2]
    if almindeligt_navn(besk["fornavn"], besk["efternavn"]) and not steder:
        return []  # der stod en Jens Pedersen i hver eneste avis
    q = f'"{navn}" AND py:[{fra} TO {til}]'
    if steder:
        q += " AND (" + " OR ".join(f'"{s}"' for s in dict.fromkeys(x.replace('"', "") for x in steder)) + ")"
    params = [("query", q), *(("fields", f) for f in AVIS_FELTER), ("max", "40"), ("structure", "content"), ("format", "JSON")]
    raa = svar = await op.json(AVISER_API, params, "aviser")
    if isinstance(svar, dict):
        svar = next((v for v in svar.values() if isinstance(v, list)), [])
    svar = [dict(zip(AVIS_FELTER, x)) if isinstance(x, list) else x for x in svar or []]
    ud = []
    for x in svar or []:
        if not isinstance(x, dict):
            continue
        en = lambda k: (x.get(k)[0] if isinstance(x.get(k), list) and x.get(k) else x.get(k)) or ""  # noqa: E731
        tekst = " ".join(x["fulltext_org"]) if isinstance(x.get("fulltext_org"), list) else str(x.get("fulltext_org") or "")
        score, grunde, udsnit = _omtale(besk, _ren(tekst), 45)
        if not score:
            continue
        dag = str(en("timestamp"))[:10]
        d = aar((besk.get("doed") or {}).get("dato"))
        if d and aar(dag) in (d, d + 1):
            score = min(88, score + 12)
            grunde.append("fra tiden omkring dødsfaldet")
        link = _avis_link(x, navn)
        ud.append({"kilde": {"navn": KILDER["aviser"]["navn"], "id": str(en("recordID") or link), "url": link, "titel": f"{_avis_navn(str(en('familyId')))} {_dk_dato(dag)}"},
                   "uddrag": udsnit, "score": score, "grunde": grunde, "aar": aar(dag)})
    if tjek and (not ud or all(x["kilde"]["url"] == AVISER_SIDE for x in ud)):  # kun ved kildetjekket med H.C. Andersen: vis hvordan svaret ser ud, så fejlen kan findes
        foerste = svar[0] if svar else raa
        _LOGGER.warning("Stamtræ: aviserne gav %s rækker, men de kunne ikke bruges helt. Første: %s", len(svar),
                        {k: str(v)[:80] for k, v in foerste.items()} if isinstance(foerste, dict) else repr(foerste)[:200])
    return _bedste(ud, maks)


async def wikipedia_soeg(op: Opslag, besk: dict, maks: int = 3) -> list[dict]:
    navn = f"{besk.get('fornavn','')} {besk.get('efternavn','')}".strip().replace('"', "")
    if not besk.get("fornavn") or not besk.get("efternavn"):
        return []
    aarstal = aar((besk.get("foedt") or {}).get("dato")) or aar((besk.get("doed") or {}).get("dato"))
    svar = await op.json(WIKIPEDIA_API, {"action": "query", "list": "search", "srsearch": f'"{navn}"' + (f" {aarstal}" if aarstal else ""), "srlimit": "15",
                                         "srprop": "snippet", "format": "json"}, "wikipedia")
    ud = []
    for x in ((svar or {}).get("query") or {}).get("search", []):
        titel = x.get("title", "")
        score, grunde, udsnit = _omtale(besk, f"{titel}. {_ren(x.get('snippet', ''))}", 38)
        if score:
            ud.append({"kilde": {"navn": "Wikipedia", "id": titel, "url": "https://da.wikipedia.org/wiki/" + titel.replace(" ", "_"), "titel": titel},
                       "uddrag": udsnit, "score": score, "grunde": grunde})
    return _bedste(ud, maks)


async def lex_soeg(op: Opslag, besk: dict, maks: int = 3) -> list[dict]:
    navn = f"{besk.get('fornavn','')} {besk.get('efternavn','')}".strip()
    if not besk.get("fornavn") or not besk.get("efternavn"):
        return []
    svar = await op.json(LEX_API, {"query": navn, "limit": "10"}, "lex")
    ud = []
    for x in svar if isinstance(svar, list) else []:
        if not isinstance(x, dict):
            continue
        url = x.get("article_url") or x.get("permalink") or ""
        titel = x.get("headword") or x.get("title") or ""
        if not str(url).startswith("https://"):
            continue
        tekst = _ren(". ".join(str(x.get(k) or "") for k in ("clarification", "first_two_sentences", "snippet")))
        score, grunde, udsnit = _omtale(besk, f"{titel}. {tekst}", 38)
        if score:
            ud.append({"kilde": {"navn": "Lex", "id": str(url), "url": str(url), "titel": titel}, "uddrag": udsnit, "score": score, "grunde": grunde})
    return _bedste(ud, maks)


def _bedste(fund: list[dict], maks: int) -> list[dict]:
    set_, ud = set(), []
    for f in sorted(fund, key=lambda x: -x["score"]):
        if f["kilde"]["id"] not in set_:
            set_.add(f["kilde"]["id"])
            ud.append(f)
    return ud[:maks]


def _dk_dato(iso: str) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", iso)
    return f"{int(m[3])}.{int(m[2])}.{m[1]}" if m else iso


OMTALE_SOEG: dict[str, Callable[..., Awaitable[list[dict]]]] = {"aviser": aviser_soeg, "wikipedia": wikipedia_soeg, "lex": lex_soeg}


# ==================================================================== udforskeren


class Udforsker:
    def __init__(self, trae: Trae, ft: Folketaellinger | None = None) -> None:
        self.trae = trae
        self.ft = ft
        self.koerer = False
        self.status: dict = {"koerer": False, "sidst": 0, "nye": 0, "opslag": 0, "fejl": "", "nu": "", "kilder": {}}

    def _skal(self, pid: str, noegle: str, dage: int) -> bool:
        ts = (self.trae.tjek.get(pid) or {}).get(noegle, 0)
        return time.time() - ts > dage * 86400

    def _marker(self, pid: str, noegle: str) -> None:
        self.trae.tjek.setdefault(pid, {})[noegle] = int(time.time())

    def _raekkefoelge(self) -> list[str]:
        """Personerne tættest på roden først."""
        t = self.trae
        rod = t.indst.get("rod")
        set_, rk = ([rod] if rod in t.personer else []), []
        sete = set(set_)
        while set_:
            rk += set_
            nye = []
            for x in set_:
                for y in t.foraeldre(x) + t.partnere(x) + t.boern(x):
                    if y not in sete:
                        sete.add(y)
                        nye.append(y)
            set_ = nye
        rk += [p for p in t.personer if p not in sete]
        return rk

    async def koer(self, session: aiohttp.ClientSession, gem, kun: str | None = None) -> int:
        """Én runde. `gem` kaldes for at gemme. Returnerer antal nye forslag."""
        if self.koerer:
            return 0
        self.koerer = True
        t = self.trae
        til = t.indst.get("kilder") or {}
        min_score = int(t.indst.get("min_score") or 60)
        op = Opslag(session, mellemrum=3.0, maks_pause=65)  # i baggrunden er der god tid
        nye = 0
        kst = {k: {"opslag": 0, "nye": 0, "fejl": "", "i_traek": 0} for k in KILDER if til.get(k, True) and (k != "folketaelling" or (self.ft and self.ft.antal))}
        self.status.update({"koerer": True, "nye": 0, "fejl": "", "opslag": 0, "kilder": kst, "personer": 0})
        try:
            if til.get("wikitree", True):
                try:
                    await self._genvurder(op)
                except FEJL as e:
                    _LOGGER.info("Stamtræ: kunne ikke genvurdere gamle forslag nu (%s)", type(e).__name__)
            for pid in ([kun] if kun else self._raekkefoelge()):
                if op.antal >= MAKS_OPSLAG_PR_KOERSEL:
                    break
                p = t.personer.get(pid)
                if not p or (t.indst.get("kun_doede", True) and t.lever(pid) and not kun):
                    continue
                if not p.get("fornavn"):
                    continue
                self.status["nu"] = f"{p.get('fornavn', '')} {p.get('efternavn', '')}".strip()
                self.status["personer"] += 1
                for k, st in kst.items():
                    if st["i_traek"] >= 3 or pid not in t.personer:
                        continue  # siden er nede: prøv igen i næste runde
                    foer = op.pr_side.get(k, 0)
                    try:
                        n = await self._en_kilde(op, k, pid, min_score, bool(kun))
                        nye += n
                        st["nye"] += n
                        if op.pr_side.get(k, 0) > foer:
                            st["i_traek"], st["fejl"] = 0, ""
                    except FEJL as e:
                        travlt = isinstance(e, IkkeData) or (isinstance(e, aiohttp.ClientResponseError) and e.status in (429, 503))
                        st["i_traek"] = 3 if travlt else st["i_traek"] + 1
                        st["fejl"] = f"HTTP {e.status}" if isinstance(e, aiohttp.ClientResponseError) else f"svarede ikke med data: {e}" if isinstance(e, IkkeData) else type(e).__name__
                        if st["i_traek"] == 3:
                            _LOGGER.warning("Stamtræ: %s svarer ikke rigtigt (%s) og springes over i denne runde", KILDER[k]["navn"], st["fejl"])
                    st["opslag"] = op.pr_side.get(k, 0)
                self.status.update({"opslag": op.antal, "nye": nye})
            nede = [KILDER[k]["navn"] for k, st in kst.items() if st["fejl"]]
            self.status["fejl"] = ("Kunne ikke nå " + ", ".join(nede) + ". Prøver igen næste gang.") if nede else ""
            await gem()
        finally:
            self.koerer = False
            self.status.update({"koerer": False, "sidst": int(time.time()), "nu": "", "opslag": op.antal, "nye": nye})
            _LOGGER.info("Stamtræ: søgning færdig, %s opslag, %s nye fund (%s)", op.antal, nye,
                         ", ".join(f"{k}: {st['opslag']} opslag{' FEJL ' + st['fejl'] if st['fejl'] else ''}" for k, st in kst.items()))
        return nye

    async def _en_kilde(self, op: Opslag, kilde: str, pid: str, min_score: int, tving: bool) -> int:
        """Slå én person op i én kilde – hvis det er ved at være tid. Returnerer antal nye forslag."""
        t = self.trae
        eks = t.personer[pid].get("eksterne") or {}
        if KILDER[kilde]["slags"] == "person" and eks.get(kilde):
            if not (tving or self._skal(pid, kilde + "_rel", SLAEGT_GENTJEK_DAGE)):
                return 0
            nye = await (self._wt_slaegt if kilde == "wikitree" else self._wd_slaegt)(op, pid, eks[kilde])
            self._marker(pid, kilde + "_rel")
            return nye
        if not (tving or self._skal(pid, kilde, GENTJEK_DAGE)):
            return 0
        besk = t.beskriv(pid)
        if not (aar(besk["foedt"].get("dato")) or aar(besk["doed"].get("dato")) or besk["skoen"] or besk["far"] or besk["mor"]):
            return 0  # et navn alene giver kun tilfældige fund
        if kilde == "wikitree":
            nye = await self._wt_match(op, pid, besk, min_score)
        elif kilde == "wikidata":
            nye = await self._wd_match(op, pid, besk, min_score)
        elif kilde == "folketaelling":
            op.pr_side[kilde] = op.pr_side.get(kilde, 0) + 1
            nye = 0
            for f in await asyncio.to_thread(self.ft.soeg, besk, t.familie(pid), 10, 1, min_score):
                if pid in t.personer:
                    nye += int(t.tilfoej_forslag(ft_forslag(pid, f)))
        else:
            nye = 0
            for f in await OMTALE_SOEG[kilde](op, besk):
                if f["score"] >= min_score and pid in t.personer:
                    nye += int(t.tilfoej_forslag({"type": "omtale", "til": pid, "rolle": "", "person": {}, "kilde": f["kilde"], "score": f["score"],
                                                  "grunde": f["grunde"], "uddrag": f["uddrag"]}))
        self._marker(pid, kilde)
        return nye

    # ---------------------------------------------------------------- match: er det samme person?
    def _match_forslag(self, pid: str, kandidat: dict, kilde: dict, score: int, grunde: list, min_score: int, familie: dict | None = None, slaegt: dict | None = None) -> int:
        if score < min_score or pid not in self.trae.personer:
            return 0
        mine = self.trae.familie(pid)
        point, _, sikre = familie_passer(mine, slaegt) if slaegt else (0, [], 0)
        if fejl := ikke_samme({**self.trae.beskriv(pid), "kendte": self.trae.kendte_steder(pid)}, kandidat, mine, _wt_familie(slaegt) if slaegt else None, sikre, point):
            _LOGGER.debug("Stamtræ: %s %s på %s er sorteret fra: %s", kandidat.get("fornavn"), kandidat.get("efternavn"), kilde["navn"], fejl)
            return 0
        # er kandidaten allerede en anden person i træet, så spring over
        if self.trae.find_ekstern(kilde["navn"].lower(), kilde["id"]):
            return 0
        return int(self.trae.tilfoej_forslag({"type": "match", "til": pid, "rolle": "", "person": kandidat, "kilde": kilde,
                                              "score": score, "grunde": grunde, **({"familie": familie, "vurderet": VURDERING} if familie is not None else {})}))

    async def _wt_match(self, op: Opslag, pid: str, besk: dict, min_score: int) -> int:
        vurderet = []
        for m in await wt_soeg(op, besk):
            kand = wt_til_person(m)
            vurderet.append((*score_match(besk, kand), kand, m["Name"]))
        vurderet.sort(key=lambda x: -x[0])
        nye = 0
        for score, grunde, kand, navn in vurderet[:5]:
            kort = slaegt = None
            if score >= min(min_score, 50):  # er det også den samme familie?
                slaegt = await wt_slaegt(op, navn)
                score, grunde, kort = self._med_familie(pid, kand, slaegt)
            nye += self._match_forslag(pid, kand, wt_kilde(navn), score, grunde, min_score, kort, slaegt)
        return nye

    def _med_familie(self, pid: str, kand: dict, p: dict) -> tuple[int, list[str], dict]:
        """Hvor godt passer kandidaten, når familien også regnes med?"""
        mine = self.trae.familie(pid)
        plus, mere, sikre = familie_passer(mine, p)
        score, grunde = score_match({**self.trae.beskriv(pid), "_beviser": sikre}, kand)
        if sikre:
            grunde = [g for g in grunde if "almindeligt navn" not in g]
        return _loft(max(0, min(99, score + plus)), grunde), mere + grunde, familie_kort(mine, p)

    async def _genvurder(self, op: Opslag) -> None:
        """Forslag, der er regnet ud på en ældre måde: hent familien, og regn sikkerheden ud igen."""
        t = self.trae
        for f in [x for x in t.afventer() if x["type"] == "match" and x["kilde"]["navn"] == "WikiTree" and x.get("vurderet") != VURDERING and x["til"] in t.personer]:
            p = await wt_slaegt(op, f["kilde"]["id"])
            if not p or f.get("status") != "afventer" or f["til"] not in t.personer:
                continue
            score, grunde, f["familie"] = self._med_familie(f["til"], f["person"], p)
            f["vurderet"] = VURDERING
            if not any("står som" in g for g in f.get("grunde") or []):  # ellers bygger det på en kobling, der er godkendt
                f["score"], f["grunde"] = score, grunde

    async def _wd_match(self, op: Opslag, pid: str, besk: dict, min_score: int) -> int:
        pers = await wd_soeg(op, besk)
        vurderet = sorted(((*score_match(besk, d), q, dict(d)) for q, d in pers.items()), key=lambda x: -x[0])
        return sum(self._match_forslag(pid, d, wd_kilde(q, d.pop("_beskrivelse", "")), _loft(score, grunde), grunde, min_score) for score, grunde, q, d in vurderet[:2])

    # ---------------------------------------------------------------- slægtninge fra en fundet person
    def _passer_ikke(self, pid: str, rolle: str, kand: dict) -> str:
        """Kan personen være far/mor/barn her? Returnerer en forklaring, hvis ikke."""
        mig = self.trae.beskriv(pid)
        if rolle in ("far", "mor", "foraelder"):
            return alder_passer_ikke(kand, mig, rolle)
        return alder_passer_ikke(mig, kand) if rolle == "barn" else ""

    def _slaegtning(self, pid: str, rolle: str, kand: dict, kilde: dict, anden: str | None = None, gift: dict | None = None, tvivl: str = "") -> int:
        """Lav et forslag om en slægtning – medmindre personen allerede findes i træet på samme plads."""
        t = self.trae
        if pid not in t.personer:
            return 0
        k = kilde["navn"].lower()
        allerede = t.find_ekstern(k, kilde["id"])
        relationer = {"far": t.foraeldre, "mor": t.foraeldre, "foraelder": t.foraeldre, "barn": t.boern, "partner": t.partnere}[rolle](pid)
        if allerede and allerede in relationer:
            return 0
        # Har vi allerede en person på pladsen der ligner? Så foreslå at det er samme person i stedet
        for x in relationer:
            if (t.personer[x].get("eksterne") or {}).get(k):
                continue
            score, grunde = score_match(t.beskriv(x), kand)
            graense = 45 if rolle in ("far", "mor", "partner") else 55  # på en plads med kun én person er navnet næsten nok
            if score >= graense:
                return int(t.tilfoej_forslag({"type": "match", "til": x, "rolle": "", "person": kand, "kilde": kilde, "score": max(score, 80 if graense == 45 else score),
                                              "grunde": [g for g in grunde if "kun navnet" not in g] + [f"står som {ROLLE.get(rolle, rolle)} på {kilde['navn']}"]}))
        if rolle in ("far", "mor") and len(t.foraeldre(pid)) >= 2:
            return 0
        tilbyd = {"type": "slaegtning", "til": pid, "rolle": rolle, "person": kand, "kilde": kilde, "score": 90,
                  "grunde": [f"står som {ROLLE.get(rolle, rolle)} på {kilde['navn']}"]}
        if fejl := kilden_tvivler(kand):
            tilbyd.update({"score": 10, "grunde": [f"⚠ kilden er selv i tvivl: »{fejl}«"]})
        elif fejl := self._passer_ikke(pid, rolle, kand):
            tilbyd.update({"score": 15, "grunde": [f"⚠ kan ikke passe: {fejl}"]})
        elif tvivl:
            tilbyd["score"] = 50
            tilbyd["grunde"].append(tvivl)
        if anden:
            tilbyd["anden_foraelder"] = anden
        if gift:
            tilbyd["gift"] = gift
        return int(t.tilfoej_forslag(tilbyd))

    async def _wt_slaegt(self, op: Opslag, pid: str, navn: str) -> int:
        p = await wt_slaegt(op, navn)
        if not p:
            return 0
        nye = 0
        far_id, mor_id = p.get("Father"), p.get("Mother")
        tvivl = self._tvivl(pid, p)
        for x in (p.get("Parents") or {}).values():
            if not isinstance(x, dict) or not x.get("Name"):
                continue
            rolle = "far" if x.get("Id") == far_id else "mor" if x.get("Id") == mor_id else "foraelder"
            nye += self._slaegtning(pid, rolle, wt_til_person(x), wt_kilde(x["Name"]), tvivl=tvivl)
        ider = {}
        for x in (p.get("Spouses") or {}).values():
            if not isinstance(x, dict) or not x.get("Name"):
                continue
            ider[x.get("Id")] = x["Name"]
            gift = {"dato": norm_dato(x.get("marriage_date") or ""), "sted": x.get("marriage_location") or ""}
            nye += self._slaegtning(pid, "partner", wt_til_person(x), wt_kilde(x["Name"]), gift=gift if gift["dato"] or gift["sted"] else None, tvivl=tvivl)
        mig = p.get("Id")
        for x in (p.get("Children") or {}).values():
            if not isinstance(x, dict) or not x.get("Name"):
                continue
            anden_id = x.get("Mother") if x.get("Father") == mig else x.get("Father")
            nye += self._slaegtning(pid, "barn", wt_til_person(x), wt_kilde(x["Name"]), anden=ider.get(anden_id), tvivl=tvivl)
        if (far_id or mor_id) and not tvivl:
            nye += await self._wt_hel_gren(op, pid, navn)
        return nye

    def _tvivl(self, pid: str, p: dict) -> str:
        """Er der noget ved familien på WikiTree der tyder på, at det er en anden person med samme navn?"""
        for x in (p.get("Children") or {}).values():
            if isinstance(x, dict) and x.get("Name") and self._passer_ikke(pid, "barn", wt_til_person(x)):
                return "⚠ et af børnene passer ikke i alder – tjek, om det er den rigtige person"
        for x in (p.get("Parents") or {}).values():
            if isinstance(x, dict) and x.get("Name") and self._passer_ikke(pid, "foraelder", wt_til_person(x)):
                return "⚠ en af forældrene passer ikke i alder – tjek, om det er den rigtige person"
        if familie_passer(self.trae.familie(pid), p)[0] < 0:
            return "⚠ familien er en anden end den, du har i træet"
        return ""

    async def _wt_hel_gren(self, op: Opslag, pid: str, navn: str) -> int:
        """Er der flere generationer over personen på WikiTree, så tilbyd dem samlet."""
        t = self.trae
        # ligger der allerede en gren for en efterkommer, dækker den også denne person
        if any(f["type"] == "gren" and f["status"] == "afventer" and any(x["id"] == navn for x in f.get("personer") or []) for f in t.forslag.values()):
            return 0
        personer, baand = await wt_gren(op, navn)
        nye = [x for x in personer if not t.find_ekstern("wikitree", x["id"])]
        if len(nye) < 3 or pid not in t.personer:
            return 0  # én eller to klares af de almindelige forslag
        gen = max(x["gen"] for x in personer)
        return int(t.tilfoej_forslag({"type": "gren", "til": pid, "rolle": "aner", "person": {}, "kilde": wt_kilde(navn), "score": 88, "personer": personer, "baand": baand,
                                      "grunde": [f"{len(nye)} nye aner i {gen} generationer", "bygger på en person du har godkendt"]}))

    async def _wd_slaegt(self, op: Opslag, pid: str, q: str) -> int:
        ent = (await wd_hent(op, [q])).get(q)
        if not ent:
            return 0
        roller = [("far", x) for x in _wd_ids(ent, "P22")] + [("mor", x) for x in _wd_ids(ent, "P25")] + \
                 [("partner", x) for x in _wd_ids(ent, "P26")] + [("barn", x) for x in _wd_ids(ent, "P40")[:20]]
        if not roller:
            return 0
        pers = await wd_til_personer(op, await wd_hent(op, sorted({x for _, x in roller})))
        nye = 0
        for rolle, x in roller:
            if x in pers:
                d = dict(pers[x])
                nye += self._slaegtning(pid, rolle, d, wd_kilde(x, d.pop("_beskrivelse", "")))
        return nye


VURDERING = 2  # hæves, når udregningen bliver bedre, så forslag der venter, bliver regnet om
_WT_ROLLER = (("partner", "Spouses"), ("barn", "Children"), ("foraelder", "Parents"))
_SLAGS = {"barnet": "barn", "manden": "partner", "hustruen": "partner", "ægtefællen": "partner", "faderen": "foraelder", "moderen": "foraelder"}


def _wt_familie(p: dict) -> dict[str, list[dict]]:
    return {r: [wt_til_person(x) for x in (p.get(f) or {}).values() if isinstance(x, dict) and x.get("Name")] if isinstance(p.get(f), dict) else [] for r, f in _WT_ROLLER}


def familie_passer(mine: list[dict], p: dict) -> tuple[int, list[str], int]:
    """Sammenlign den familie man kender, med familien på WikiTree.

    Returnerer (point, grunde, antal sikre): plus hvis nogen går igen, minus hvis det er helt andre. Et barn ved navn Rasmus er ikke noget bevis i sig selv."""
    deres = _wt_familie(p)
    sikre, svage, sammenlignet, brugt = [], [], {"barn": 0, "partner": 0, "foraelder": 0}, set()
    rest = [(m, _SLAGS[m["rolle"]]) for m in mine if m["rolle"] in _SLAGS and deres[_SLAGS[m["rolle"]]]]
    for _, r in rest:
        sammenlignet[r] += 1
    for grad, liste in ((2, sikre), (1, svage)):  # de sikre først, så hver person kun bruges én gang
        for m, r in list(rest):
            nr = next((i for i, d in enumerate(deres[r]) if (r, i) not in brugt and genkend(m, d, r) == grad), None)
            if nr is not None:
                brugt.add((r, nr))
                rest.remove((m, r))
                liste.append((m["rolle"], m["fornavn"] if grad == 2 else m["fornavn"].split()[0]))
    if sikre:
        return min(24, 12 * len(sikre)), [f"{r} {n} står der også" for r, n in sikre[:3]], len(sikre)
    ukendte = len([d for i, d in enumerate(deres["barn"]) if d["fornavn"] not in UDEN_NAVN.values() and ("barn", i) not in brugt])
    boern_igen = sum(r == "barnet" for r, _ in svage)
    grunde = [f"⚠ {r} {n} går igen, men det navn er meget almindeligt" for r, n in svage[:2]]
    if ukendte and sammenlignet["barn"] - boern_igen >= 2:
        return (-15, [*grunde, "⚠ de andre børn er ikke de samme som i dit træ"], 0) if svage else (-35, ["⚠ børnene er nogle andre end dem, du har i træet"], 0)
    if svage:
        return min(8, 4 * len(svage)), grunde, 0
    if sammenlignet["partner"] or sammenlignet["foraelder"]:
        return -15, ["⚠ familien er en anden end den, du har i træet"], 0
    return 0, [], 0


def familie_kort(mine: list[dict], p: dict) -> dict[str, list[dict]]:
    """Familien på WikiTree i kort form, så man selv kan sammenligne på godkend-kortet."""
    ud = {}
    for r, liste in _wt_familie(p).items():
        rk = [{"navn": f"{d['fornavn']} {d['efternavn']}".strip(), "foedt": aar((d.get("foedt") or {}).get("dato")),
               "ens": max((genkend(m, d, r) for m in mine if _SLAGS.get(m["rolle"]) == r), default=0) == 2} for d in liste]
        ud[r] = sorted(rk, key=lambda x: x["foedt"] or 9999)[:16]
    return ud


def _loft(score: int, grunde: list[str]) -> int:
    """Hedder personen noget helt almindeligt, og er der kun et årstal at gå efter, så kan det være hvem som helst."""
    return min(score, 48) if any("almindeligt navn" in g for g in grunde) else score


def ft_forslag(pid: str, f: dict) -> dict:
    """Et fund i en folketælling som forslag til godkendelse."""
    return {"type": "ft", "til": pid, "rolle": "", "person": f["person"], "kilde": f["kilde"], "score": f["score"], "grunde": f["grunde"], "husstand": f["husstand"],
            "aar": f["aar"], "sogn": f.get("sogn", "")}


ROLLE = {"far": "far", "mor": "mor", "foraelder": "forælder", "partner": "ægtefælle", "barn": "barn"}


# ==================================================================== søg i alle kilder på én gang


def _saml(fund: list[dict]) -> list[dict]:
    """Samme person fundet flere steder vises kun én gang, med alle kilderne på."""
    ud: list[dict] = []
    for f in sorted(fund, key=lambda x: -x["score"]):
        p = f["person"]
        for g in ud:
            q = g["person"]
            if f["kilde"]["navn"] == g["kilde"]["navn"]:
                continue
            andet = g["kilde"]["navn"].lower()
            ens_id = (p.get("eksterne") or {}).get(andet) == g["kilde"]["id"] or (q.get("eksterne") or {}).get(f["kilde"]["navn"].lower()) == f["kilde"]["id"]
            a, b = aar((p.get("foedt") or {}).get("dato")), aar((q.get("foedt") or {}).get("dato"))
            if ens_id or (a and a == b and score_match(p, q)[0] >= 80):
                g.setdefault("ogsaa", []).append(f["kilde"])
                q["eksterne"] = {**(p.get("eksterne") or {}), **(q.get("eksterne") or {})}
                for k, v in p.items():
                    if not q.get(k) and v:
                        q[k] = v
                break
        else:
            ud.append(f)
    return ud


async def soeg_alt(session: aiohttp.ClientSession, besk: dict, kilder: list[str] | None = None, ft: Folketaellinger | None = None, familie: list[dict] | None = None) -> dict:
    """Søgning startet fra appen: alle kilder spørges samtidig. En side der er nede, stopper ikke de andre."""
    op = Opslag(session)
    personer: list[dict] = []
    omtaler: list[dict] = []
    taellinger: list[dict] = []
    status: dict[str, dict] = {}
    har_foedt = bool(aar((besk.get("foedt") or {}).get("dato")))

    def med_score(d: dict) -> tuple[int, list]:
        s, g = score_match(besk, d) if besk.get("fornavn") else ((55, []) if not besk.get("efternavn") else (round(50 * _en(besk, d)), []))
        return s, g

    async def en(k: str) -> None:
        t0 = time.monotonic()
        try:
            async with asyncio.timeout(40):
                if k == "wikitree":
                    fund = []
                    for m in await wt_soeg(op, besk, limit=25, maks_varianter=3):
                        d = wt_til_person(m)
                        s, g = med_score(d)
                        fund.append({"person": d, "kilde": wt_kilde(m["Name"]), "score": s, "grunde": g})
                    fund = [f for f in fund if f["score"] > 0]
                    personer.extend(fund)
                elif k == "wikidata":
                    fund = []
                    for q, d in (await wd_soeg(op, besk)).items():
                        d = dict(d)
                        kl = wd_kilde(q, d.pop("_beskrivelse", ""))
                        s, g = med_score(d)
                        if s >= (45 if har_foedt else 25):
                            fund.append({"person": d, "kilde": kl, "score": s, "grunde": g})
                    personer.extend(fund)
                elif k == "folketaelling":
                    fund = await asyncio.to_thread(ft.soeg, besk, familie, 12, 3, 45)
                    taellinger.extend(fund)
                else:
                    fund = await OMTALE_SOEG[k](op, besk)
                    omtaler.extend(fund)
            status[k] = {"navn": KILDER[k]["navn"], "ok": True, "antal": len(fund)}
        except FEJL as e:
            _LOGGER.debug("Stamtræ: søgning på %s fejlede: %r", k, e)
            status[k] = {"navn": KILDER[k]["navn"], "ok": False, "antal": 0,
                         "fejl": "svarede ikke i tide" if isinstance(e, asyncio.TimeoutError) else "kunne ikke nås lige nu"}
        status[k]["sek"] = round(time.monotonic() - t0, 1)

    await asyncio.gather(*(en(k) for k in (kilder or KILDER) if k in KILDER and (k != "folketaelling" or (ft and ft.antal))))
    omtaler.sort(key=lambda x: -x["score"])
    return {"resultater": _saml(personer)[:40], "omtaler": omtaler[:12], "folketaellinger": taellinger, "kilder": {k: status[k] for k in KILDER if k in status}}


def _en(besk: dict, d: dict) -> float:
    from .hjaelp import navn_lighed
    return max((navn_lighed(besk["efternavn"], x) for x in [d.get("efternavn", ""), *(d.get("andre") or [])] if x), default=0)


async def tjek_kilder(session: aiohttp.ClientSession) -> dict:
    """Prøv hver kilde med kendte, historiske personer – så man kan se, om siderne svarer. Der sendes intet fra træet."""
    hca = {"fornavn": "Hans Christian", "efternavn": "Andersen", "koen": "M", "foedt": {"dato": "1805-04-02", "sted": "Odense"}, "doed": {"dato": "1875-08-04", "sted": "København"},
           "far": "", "mor": "", "andre": [], "skoen": None, "erhverv": "", "steder": ["Odense"]}
    r = await soeg_alt(session, hca, [k for k in KILDER if k not in ("aviser", "folketaelling")])
    # i aviserne skrev de »H. C. Andersen«
    r["kilder"].update((await soeg_alt(session, {**hca, "fornavn": "H. C.", "steder": [], "tjek": True}, ["aviser"]))["kilder"])
    for k, st in r["kilder"].items():
        if st["ok"] and not st["antal"]:
            st.update({"ok": False, "fejl": "svarer, men gav ingen fund på en kendt person"})
    daarlige = [f"{st['navn']}: {st['fejl']}" for st in r["kilder"].values() if not st["ok"]]
    if daarlige:
        _LOGGER.warning("Stamtræ: kildetjek fandt problemer (%s)", "; ".join(daarlige))
    else:
        _LOGGER.info("Stamtræ: kildetjek, alle kilder svarer")
    return r["kilder"]
