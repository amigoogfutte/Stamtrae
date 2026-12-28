"""Hvor ligger stederne i træet? Slår stednavne op på OpenStreetMap (Nominatim), så de kan vises på et kort.

Der sendes kun stednavne, aldrig navne på personer, og højst ét opslag i sekundet. Svarene gemmes i /config/stamtrae/steder.json,
så hvert sted kun slås op én gang. Der søges først, når nogen åbner kortet.

Mange sogne hedder det samme (der er tre Horne i Danmark). Derfor gemmes alle kandidater, og den vælges, der ligger nærmest de steder,
hvor familien ellers har været. Et stort sted går forud for et lille, og »Rynkeby«, »Rynkeby sogn« og »Rynkeby Kirke« placeres samlet.
Det kan rettes på kortet.
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import time
from statistics import median
from typing import TYPE_CHECKING

import aiohttp

from .const import NOMINATIM_API, USER_AGENT
from .data import laes_json, skriv_json

if TYPE_CHECKING:
    from .data import Trae

_LOGGER = logging.getLogger(__name__)

_LANDE = {"sverige": "se", "norge": "no", "tyskland": "de", "slesvig": "de", "holsten": "de", "finland": "fi", "polen": "pl", "england": "gb", "skotland": "gb", "holland": "nl",
          "usa": "us", "amerika": "us", "canada": "ca", "australien": "au", "new zealand": "nz", "grønland": "gl", "færøerne": "fo", "island": "is", "israel": "il", "frankrig": "fr"}
_EGNE = {"salling", "hindsholm", "fyn", "sjælland", "jylland", "samsø", "langeland", "lolland", "falster", "møn", "ærø", "bornholm", "thy", "mors", "himmerland", "vendsyssel", "djursland"}
_STOEJ = re.compile(r"\b(sogn|sogns|amt|herred|købstad|landsogn|kommune|by|danmark|denmark|hospital|fattiggård)\b", re.I)
_KIRKE = re.compile(r"\s(mark|kirke|kirkegård|gl\.? kirkegård|ny kirkegård)$", re.I)
_IKKE_STEDER = {"hjemmedøbt", "hjemme", "døbt hjemme", "ukendt", "borgerligt", "udlandet"}
_ANDRE_NAVNE = {"diernisse": "diernæs"}  # byer, OpenStreetMap ikke kender: brug sognet
UDGAVE = 2  # hæves, når alle steder skal slås op igen
_ORDENTLIG = ("place", "boundary", "building", "highway", "landuse", "natural", "amenity", "historic", "man_made", "tourism")


def noegle(sted: str) -> str:
    return " ".join(sted.lower().replace("aa", "å").split())


def soegeord(sted: str) -> tuple[list[str], str]:
    """De søgninger der skal prøves for et sted, den mest præcise først, og landet."""
    dele = [" ".join(_STOEJ.sub(" ", x).split()) for x in re.sub(r"\([^)]*\)", " ", sted).split(",")]
    dele = [x for x in dele if x and x.lower() not in _IKKE_STEDER]
    land = "dk"
    if dele and dele[-1].lower() in _LANDE:
        land = _LANDE[dele.pop().lower()]
    if not dele:
        return [], land
    ud = [", ".join(dele)]
    if len(dele) > 1 and (dele[-1].lower() in _EGNE or dele[-1].lower().startswith("sankt")):  # "Lem, Salling" og "Odense, Sankt Hans"
        ud.append(dele[0])
    for i in range(1, len(dele)):  # en gård, der ikke findes mere: brug sognet
        ud.append(", ".join(dele[i:]))
        if len(dele) - i == 2:
            ud.append(dele[i])
    if len(dele) == 1 and _KIRKE.search(dele[0]):  # en kirkegård, der ikke er på kortet: brug sognet
        ud.append(_KIRKE.sub("", dele[0]))
    ud.extend(_ANDRE_NAVNE[x.lower()] for x in list(ud) if x.lower() in _ANDRE_NAVNE)
    return list(dict.fromkeys(ud)), land


def _stamme(n: str) -> str:
    """»rynkeby sogn« og »rynkeby kirke« → »rynkeby«"""
    return _KIRKE.sub("", " ".join(_STOEJ.sub(" ", n.split(",")[0]).split()))


def _fjern(km: float) -> float:
    """0 for lige ved siden af, og tæt på 1 langt væk. 20 eller 60 km gør en forskel; 200 eller 240 km gør ikke."""
    return km / (km + 40)


def afstand(a: tuple | list, b: tuple | list) -> float:
    """Kilometer mellem to punkter."""
    f1, f2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((f2 - f1) / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(min(1, math.sqrt(h)))


class Steder:
    def __init__(self, mappe) -> None:
        self.fil = mappe / "steder.json"
        self.kand: dict[str, list] = {}
        self.valgt: dict[str, list] = {}
        self.koerer = False
        self.fejl = ""

    def load(self) -> None:
        d = laes_json(self.fil, {})
        self.kand, self.valgt = d.get("kand", {}) if d.get("udgave") == UDGAVE else {}, d.get("valgt", {})

    def gem(self) -> None:
        skriv_json(self.fil, {"udgave": UDGAVE, "kand": self.kand, "valgt": self.valgt})

    @staticmethod
    def i_traeet(trae: Trae) -> dict[str, list[tuple[str, str]]]:
        """Alle steder i træet: nøgle → [(person, hændelse)]."""
        ud: dict[str, list[tuple[str, str]]] = {}
        for pid, p in trae.personer.items():
            for k in ("foedt", "doebt", "doed", "begravet"):
                if s := ((p.get(k) or {}).get("sted") or "").strip():
                    ud.setdefault(noegle(s), []).append((pid, k))
        for f in trae.familier.values():
            if s := ((f.get("gift") or {}).get("sted") or "").strip():
                ud.setdefault(noegle(s), []).extend((x, "gift") for x in f.get("partnere", []) if x in trae.personer)
        for n in _IKKE_STEDER & ud.keys():
            del ud[n]
        return ud

    def mangler(self, trae: Trae) -> list[str]:
        return [n for n in self.i_traeet(trae) if n not in self.kand]

    async def hent(self, session: aiohttp.ClientSession, trae: Trae, gem) -> None:
        """Slå de steder op, der ikke er kendt endnu."""
        if self.koerer:
            return
        self.koerer, self.fejl, i_traek = True, "", 0
        try:
            for nr, n in enumerate(self.mangler(trae)):
                try:
                    self.kand[n] = await self._slaa_op(session, n)
                    i_traek = 0
                except (aiohttp.ClientError, asyncio.TimeoutError, ValueError, KeyError, TypeError) as e:
                    i_traek += 1
                    self.fejl = f"OpenStreetMap svarer ikke ({getattr(e, 'status', '') or type(e).__name__})"
                    if i_traek >= 3:
                        _LOGGER.warning("Stamtræ: %s. Prøver igen, næste gang kortet åbnes", self.fejl)
                        break
                    await asyncio.sleep(5)
                if nr % 8 == 7:
                    await gem()
            else:
                self.fejl = "" if not i_traek else self.fejl
        finally:
            self.koerer = False
            await gem()

    async def _slaa_op(self, session: aiohttp.ClientSession, n: str) -> list:
        ord_, land = soegeord(n)
        for q in ord_:
            t0 = time.monotonic()
            par = {"q": q, "format": "jsonv2", "limit": "12", "accept-language": "da", "countrycodes": "dk,de" if q in ("flensborg", "tønder") else land}
            async with session.get(NOMINATIM_API, params=par, headers={"User-Agent": USER_AGENT}, timeout=aiohttp.ClientTimeout(total=20)) as r:
                r.raise_for_status()
                svar = await r.json(content_type=None)
            await asyncio.sleep(max(0.0, 1.1 - (time.monotonic() - t0)))
            ud = []
            foerste = noegle(q.split(",")[0])
            slags = [(x, x.get("category") or x.get("class")) for x in svar]
            slags = [x for x in slags if x[1] in _ORDENTLIG]
            bedst = [x for x in slags if x[1] == "place"] or slags  # en by frem for et stoppested
            bedst = [x for x in bedst if noegle(str(x[0].get("display_name", "")).split(",")[0]) == foerste] or bedst  # Håstrup frem for Hastrup
            for x, _ in bedst:
                p = [round(float(x["lat"]), 5), round(float(x["lon"]), 5), str(x.get("display_name", ""))[:140], q != ord_[0], round(float(x.get("importance") or 0), 3)]
                if all(afstand(p, y) > 4 for y in ud):  # samme by findes ofte både som punkt og område
                    ud.append(p)
            if ud:
                return ud
        return []

    def placer(self, trae: Trae) -> list[dict]:
        """Vælg det mest sandsynlige sted for hvert navn, og fortæl hvem der hører til."""
        brug = self.i_traeet(trae)
        plads: dict[str, list] = {}
        for n in brug:
            if n in self.valgt:
                plads[n] = self.valgt[n]
            elif len(self.kand.get(n) or []) == 1:
                plads[n] = self.kand[n][0]
        hos: dict[str, set[str]] = {}
        for n, l in brug.items():
            for pid, _ in l:
                hos.setdefault(pid, set()).add(n)
        faste = [plads[n] for n in plads for _ in brug[n]]
        midt = [median(x[0] for x in faste), median(x[1] for x in faste)] if faste else None
        slaegtning: dict[str, list[str]] = {}
        for n in brug:
            slaegtning.setdefault(_stamme(n), []).append(n)
        sikre = set(plads)
        for _ in range(3):  # et sted kan hjælpe med at placere det næste
            for n, l in brug.items():
                k = self.kand.get(n) or []
                if n in self.valgt or len(k) < 2:
                    continue
                anker = [plads[m] for m in slaegtning[_stamme(n)] if m in sikre]
                if ved := [x for x in k if any(afstand(x, y) < 6 for y in anker)]:
                    plads[n] = ved[0]
                    continue
                l = [x for m in slaegtning[_stamme(n)] for x in brug[m]]
                naer = [plads[m] for pid in {x[0] for x in l} for y in (pid, *trae.foraeldre(pid), *trae.partnere(pid), *trae.boern(pid), *trae.soeskende(pid))
                        for m in hos.get(y, ()) if _stamme(m) != _stamme(n) and m in plads]
                def daarlig(x):
                    d = _fjern(median(afstand(x, y) for y in naer)) if naer else 0
                    return d + (0.15 if naer else 1) * (_fjern(afstand(x, midt)) if midt else 0) - (x[4] if len(x) > 4 else 0)
                plads[n] = min(k, key=daarlig)
        ud = []
        for n, l in brug.items():
            p, k = plads.get(n), self.kand.get(n) or []
            ud.append({"n": n, "p": [[pid, h] for pid, h in l], "lat": p[0] if p else None, "lon": p[1] if p else None, "rettet": n in self.valgt,
                       "omtrent": bool(p and len(p) > 3 and p[3]), "kand": k if len(k) > 1 else [], "slaaet_op": n in self.kand})
        return ud

    def ret(self, n: str, lat: float, lon: float) -> None:
        self.valgt[n] = [round(float(lat), 5), round(float(lon), 5)]
