"""Udforsk slægtssider: WikiTree og Wikidata.

For hver person i træet (kun afdøde) ledes der efter samme person på siderne. Et fund bliver et forslag
("er det samme person?"). Når et fund er godkendt, hentes personens forældre, partnere og børn derfra,
og de bliver også til forslag. Intet kommer ind i træet uden at nogen har godkendt det.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time

import aiohttp

from .const import (GENTJEK_DAGE, MAKS_OPSLAG_PR_KOERSEL, SLAEGT_GENTJEK_DAGE, USER_AGENT, WIKIDATA_API, WIKITREE_API,
                    WIKITREE_APP_ID)
from .data import Trae
from .hjaelp import aar, norm_dato, score_match

_LOGGER = logging.getLogger(__name__)

WT_FELTER = "Id,Name,FirstName,MiddleName,LastNameAtBirth,LastNameCurrent,RealName,Gender,BirthDate,DeathDate,BirthLocation,DeathLocation,Father,Mother,PhotoData,IsLiving,Privacy"


class Opslag:
    """HTTP med høflig fart (højst ét kald i sekundet pr. side) og tæller."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        self.s = session
        self.antal = 0
        self._sidst: dict[str, float] = {}

    async def json(self, url: str, params: dict, side: str):
        vent = self._sidst.get(side, 0) + 1.0 - time.monotonic()
        if vent > 0:
            await asyncio.sleep(vent)
        self._sidst[side] = time.monotonic()
        self.antal += 1
        async with self.s.get(url, params=params, headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
                              timeout=aiohttp.ClientTimeout(total=30)) as r:
            r.raise_for_status()
            return await r.json(content_type=None)


# ==================================================================== WikiTree


def wt_til_person(p: dict) -> dict:
    fornavn = " ".join(x for x in (p.get("FirstName") or p.get("RealName") or "", p.get("MiddleName") or "") if x).strip()
    d = {"fornavn": fornavn, "efternavn": p.get("LastNameAtBirth") or p.get("LastNameCurrent") or "",
         "koen": {"Male": "M", "Female": "K"}.get(p.get("Gender") or "", ""),
         "eksterne": {"wikitree": p.get("Name", "")}}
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


async def wt_soeg(op: Opslag, besk: dict, limit: int = 10) -> list[dict]:
    params = {"action": "searchPerson", "appId": WIKITREE_APP_ID, "FirstName": besk["fornavn"].split()[0] if besk["fornavn"] else "",
              "LastName": besk["efternavn"], "fields": WT_FELTER, "limit": str(limit), "dateSpread": "3"}
    a = aar(besk["foedt"].get("dato"))
    if a:
        params["BirthDate"] = f"{a}-01-01"
    d = aar(besk["doed"].get("dato"))
    if d:
        params["DeathDate"] = f"{d}-01-01"
    if besk.get("koen"):
        params["Gender"] = "Male" if besk["koen"] == "M" else "Female"
    for rolle, pre in (("far", "father"), ("mor", "mother")):
        if besk.get(rolle):
            dele = besk[rolle].split()
            params[pre + "FirstName"] = dele[0]
    params = {k: v for k, v in params.items() if v}
    svar = await op.json(WIKITREE_API, params, "wikitree")
    if not isinstance(svar, list) or not svar:
        return []
    return [m for m in svar[0].get("matches") or [] if isinstance(m, dict) and m.get("Name")]


async def wt_slaegt(op: Opslag, navn: str) -> dict:
    params = {"action": "getRelatives", "appId": WIKITREE_APP_ID, "keys": navn, "fields": WT_FELTER + ",Spouses",
              "getParents": "1", "getChildren": "1", "getSpouses": "1"}
    svar = await op.json(WIKITREE_API, params, "wikitree")
    try:
        return svar[0]["items"][0]["person"]
    except (KeyError, IndexError, TypeError):
        return {}


# ==================================================================== Wikidata

WD_EGENSKABER = ("P569", "P570", "P19", "P20", "P21", "P22", "P25", "P26", "P40", "P31", "P106", "P18")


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
    for sprog in ("da", "en", "sv", "nb", "de"):
        if sprog in lb:
            return lb[sprog]["value"]
    return next((x["value"] for x in lb.values()), "")


async def wd_hent(op: Opslag, ids: list[str]) -> dict[str, dict]:
    ud: dict[str, dict] = {}
    for i in range(0, len(ids), 40):
        svar = await op.json(WIKIDATA_API, {"action": "wbgetentities", "ids": "|".join(ids[i:i + 40]), "props": "labels|claims|descriptions",
                                            "languages": "da|en|sv|nb|de", "format": "json"}, "wikidata")
        ud.update((svar or {}).get("entities") or {})
    return ud


async def wd_til_personer(op: Opslag, ents: dict[str, dict]) -> dict[str, dict]:
    """Wikidata-poster → personer (stednavne slås op samlet)."""
    steder = sorted({q for e in ents.values() for p in ("P19", "P20", "P106") for q in _wd_ids(e, p)})
    navne = {k: _label(v) for k, v in (await wd_hent(op, steder)).items()} if steder else {}
    ud = {}
    for q, e in ents.items():
        if "Q5" not in _wd_ids(e, "P31"):
            continue
        hel = _label(e)
        dele = hel.split()
        d = {"fornavn": " ".join(dele[:-1]) if len(dele) > 1 else hel, "efternavn": dele[-1] if len(dele) > 1 else "",
             "koen": {"Q6581097": "M", "Q6581072": "K"}.get((_wd_ids(e, "P21") or [""])[0], ""),
             "eksterne": {"wikidata": q}, "lever": False if _wd_dato(e, "P570") else None}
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


def wd_kilde(q: str) -> dict:
    return {"navn": "Wikidata", "id": q, "url": f"https://www.wikidata.org/wiki/{q}"}


async def wd_soeg(op: Opslag, besk: dict) -> dict[str, dict]:
    navn = (besk["fornavn"] + " " + besk["efternavn"]).strip()
    if not navn:
        return {}
    svar = await op.json(WIKIDATA_API, {"action": "wbsearchentities", "search": navn, "language": "da", "uselang": "da",
                                        "type": "item", "limit": "10", "format": "json"}, "wikidata")
    ids = [x["id"] for x in (svar or {}).get("search", []) if x.get("id")]
    if not ids:
        return {}
    return await wd_til_personer(op, await wd_hent(op, ids))


# ==================================================================== udforskeren


class Udforsker:
    def __init__(self, trae: Trae) -> None:
        self.trae = trae
        self.koerer = False
        self.status: dict = {"koerer": False, "sidst": 0, "nye": 0, "opslag": 0, "fejl": "", "nu": ""}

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
        kilder = t.indst.get("kilder") or {}
        min_score = int(t.indst.get("min_score") or 60)
        op = Opslag(session)
        nye = 0
        self.status.update({"koerer": True, "nye": 0, "fejl": "", "opslag": 0})
        try:
            for pid in ([kun] if kun else self._raekkefoelge()):
                if op.antal >= MAKS_OPSLAG_PR_KOERSEL:
                    break
                p = t.personer.get(pid)
                if not p:
                    continue
                if t.indst.get("kun_doede", True) and t.lever(pid) and not kun:
                    continue
                besk = t.beskriv(pid)
                if not besk["fornavn"]:
                    continue
                self.status["nu"] = (besk["fornavn"] + " " + besk["efternavn"]).strip()
                eks = p.get("eksterne") or {}
                try:
                    if kilder.get("wikitree", True):
                        if eks.get("wikitree"):
                            if kun or self._skal(pid, "wikitree_rel", SLAEGT_GENTJEK_DAGE):
                                nye += await self._wt_slaegt(op, pid, eks["wikitree"], min_score)
                                self._marker(pid, "wikitree_rel")
                        elif (kun or self._skal(pid, "wikitree", GENTJEK_DAGE)) and (aar(besk["foedt"].get("dato")) or aar(besk["doed"].get("dato")) or besk["far"] or besk["mor"]):
                            nye += await self._wt_match(op, pid, besk, min_score)
                            self._marker(pid, "wikitree")
                    if kilder.get("wikidata", True):
                        if eks.get("wikidata"):
                            if kun or self._skal(pid, "wikidata_rel", SLAEGT_GENTJEK_DAGE):
                                nye += await self._wd_slaegt(op, pid, eks["wikidata"], min_score)
                                self._marker(pid, "wikidata_rel")
                        elif (kun or self._skal(pid, "wikidata", GENTJEK_DAGE)) and aar(besk["foedt"].get("dato")):
                            nye += await self._wd_match(op, pid, besk, min_score)
                            self._marker(pid, "wikidata")
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                    self.status["fejl"] = f"Kunne ikke nå siden: {e}"
                    _LOGGER.debug("Stamtræ: opslag fejlede: %s", e)
                    await asyncio.sleep(2)
                self.status["opslag"] = op.antal
                self.status["nye"] = nye
            await gem()
        finally:
            self.koerer = False
            self.status.update({"koerer": False, "sidst": int(time.time()), "nu": "", "opslag": op.antal, "nye": nye})
        return nye

    # ---------------------------------------------------------------- match: er det samme person?
    def _match_forslag(self, pid: str, besk: dict, kandidat: dict, kilde: dict, score: int, grunde: list, min_score: int) -> int:
        if score < min_score:
            return 0
        # er kandidaten allerede en anden person i træet, så spring over
        k = kilde["navn"].lower()
        if self.trae.find_ekstern(k, kilde["id"]):
            return 0
        return int(self.trae.tilfoej_forslag({"type": "match", "til": pid, "rolle": "", "person": kandidat, "kilde": kilde,
                                              "score": score, "grunde": grunde}))

    async def _wt_match(self, op: Opslag, pid: str, besk: dict, min_score: int) -> int:
        nye = 0
        fund = await wt_soeg(op, besk)
        vurderet = []
        for m in fund:
            kand = wt_til_person(m)
            score, grunde = score_match(besk, kand)
            vurderet.append((score, grunde, kand, m))
        vurderet.sort(key=lambda x: -x[0])
        for score, grunde, kand, m in vurderet[:2]:
            nye += self._match_forslag(pid, besk, kand, wt_kilde(m["Name"]), score, grunde, min_score)
        return nye

    async def _wd_match(self, op: Opslag, pid: str, besk: dict, min_score: int) -> int:
        nye = 0
        pers = await wd_soeg(op, besk)
        vurderet = sorted(((*score_match(besk, d), q, d) for q, d in pers.items()), key=lambda x: -x[0])
        for score, grunde, q, d in vurderet[:2]:
            d = dict(d)
            titel = d.pop("_beskrivelse", "")
            k = wd_kilde(q)
            if titel:
                k["titel"] = titel
            nye += self._match_forslag(pid, besk, d, k, score, grunde, min_score)
        return nye

    # ---------------------------------------------------------------- slægtninge fra en fundet person
    def _slaegtning(self, pid: str, rolle: str, kand: dict, kilde: dict, anden: str | None = None, gift: dict | None = None) -> int:
        """Lav et forslag om en slægtning – medmindre personen allerede findes i træet på samme plads."""
        t = self.trae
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
            if score >= 55:
                return int(t.tilfoej_forslag({"type": "match", "til": x, "rolle": "", "person": kand, "kilde": kilde,
                                              "score": score, "grunde": grunde + [f"fundet som {rolle} på {kilde['navn']}"]}))
        if rolle in ("far", "mor") and len(t.foraeldre(pid)) >= 2:
            return 0
        tilbyd = {"type": "slaegtning", "til": pid, "rolle": rolle, "person": kand, "kilde": kilde, "score": 90,
                  "grunde": [f"står som {ROLLE.get(rolle, rolle)} på {kilde['navn']}"]}
        if anden:
            tilbyd["anden_foraelder"] = anden
        if gift:
            tilbyd["gift"] = gift
        return int(t.tilfoej_forslag(tilbyd))

    async def _wt_slaegt(self, op: Opslag, pid: str, navn: str, min_score: int) -> int:
        p = await wt_slaegt(op, navn)
        if not p:
            return 0
        nye = 0
        far_id, mor_id = p.get("Father"), p.get("Mother")
        for x in (p.get("Parents") or {}).values():
            kand = wt_til_person(x)
            rolle = "far" if x.get("Id") == far_id else "mor" if x.get("Id") == mor_id else "foraelder"
            nye += self._slaegtning(pid, rolle, kand, wt_kilde(x["Name"]))
        ider = {}
        for x in (p.get("Spouses") or {}).values():
            if not isinstance(x, dict) or not x.get("Name"):
                continue
            ider[x.get("Id")] = x["Name"]
            gift = {"dato": norm_dato(x.get("marriage_date") or ""), "sted": x.get("marriage_location") or ""}
            nye += self._slaegtning(pid, "partner", wt_til_person(x), wt_kilde(x["Name"]), gift=gift if gift["dato"] or gift["sted"] else None)
        mig = p.get("Id")
        for x in (p.get("Children") or {}).values():
            if not isinstance(x, dict) or not x.get("Name"):
                continue
            anden_id = x.get("Mother") if x.get("Father") == mig else x.get("Father")
            nye += self._slaegtning(pid, "barn", wt_til_person(x), wt_kilde(x["Name"]), anden=ider.get(anden_id))
        return nye

    async def _wd_slaegt(self, op: Opslag, pid: str, q: str, min_score: int) -> int:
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
                titel = d.pop("_beskrivelse", "")
                k = wd_kilde(x)
                if titel:
                    k["titel"] = titel
                nye += self._slaegtning(pid, rolle, d, k)
        return nye


ROLLE = {"far": "far", "mor": "mor", "foraelder": "forælder", "partner": "ægtefælle", "barn": "barn"}


async def manuel_soeg(session: aiohttp.ClientSession, kilde: str, besk: dict) -> list[dict]:
    """Søgning startet fra appen. Returnerer [{person, kilde}]."""
    op = Opslag(session)
    ud = []
    if kilde == "wikitree":
        for m in await wt_soeg(op, besk, limit=25):
            kand = wt_til_person(m)
            score, grunde = score_match(besk, kand) if besk.get("fornavn") else (0, [])
            ud.append({"person": kand, "kilde": wt_kilde(m["Name"]), "score": score, "grunde": grunde})
    elif kilde == "wikidata":
        for q, d in (await wd_soeg(op, besk)).items():
            d = dict(d)
            titel = d.pop("_beskrivelse", "")
            k = wd_kilde(q)
            if titel:
                k["titel"] = titel
            score, grunde = score_match(besk, d)
            ud.append({"person": d, "kilde": k, "score": score, "grunde": grunde})
    ud.sort(key=lambda x: -x["score"])
    return ud
