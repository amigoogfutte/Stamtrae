"""Stamtræets data: personer, familier og forslag der venter på godkendelse.

Alt ligger i /config/stamtrae/stamtrae.json. Før en import eller en gendannelse gemmes en kopi i /config/stamtrae/kopier/.
Ingen Home Assistant-afhængigheder, så logikken kan testes alene.
"""

from __future__ import annotations

import json
import os
import secrets
import time
from datetime import date
from pathlib import Path

from .folketaelling import KILDE as FT_KILDE, slaegt_i_husstanden, til_person
from .hjaelp import aar, navn_lighed, norm_dato, score_match

PERSON_FELTER = ("fornavn", "efternavn", "koen", "foedt", "doed", "doebt", "begravet", "erhverv", "noter", "lever", "kilder", "eksterne", "foto")
HAENDELSE = ("foedt", "doed", "doebt", "begravet")


def nyt_id() -> str:
    return secrets.token_hex(5)


def laes_json(f: Path, standard):
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else standard
    except (OSError, ValueError):
        return standard


def skriv_json(f: Path, data) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(f.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    os.replace(tmp, f)


def rens_person(d: dict, gammel: dict | None = None) -> dict:
    """Tag kun de kendte felter og gør datoer ensartede."""
    p = dict(gammel or {})
    for k in PERSON_FELTER:
        if k not in d:
            continue
        v = d[k]
        if k in HAENDELSE:
            v = v if isinstance(v, dict) else {}
            v = {"dato": norm_dato(v.get("dato", "")), "sted": str(v.get("sted", "") or "").strip()[:200]}
            if not v["dato"] and not v["sted"]:
                p.pop(k, None)
                continue
        elif k == "koen":
            v = v if v in ("M", "K") else ""
        elif k == "lever":
            v = v if v in (True, False) else None
        elif k == "kilder":
            v = [{"navn": str(x.get("navn", ""))[:200], "url": str(x.get("url", ""))[:500]} for x in (v or []) if isinstance(x, dict) and (x.get("navn") or x.get("url"))][:50]
        elif k == "eksterne":
            v = {str(a): str(b) for a, b in (v or {}).items() if b} if isinstance(v, dict) else {}
        elif k in ("fornavn", "efternavn", "erhverv"):
            v = " ".join(str(v or "").split())[:150]
        elif k == "noter":
            v = str(v or "")[:20000]
        elif k == "foto":
            v = str(v or "")
        p[k] = v
    return p


class Trae:
    """Hele stamtræet i hukommelsen."""

    def __init__(self, mappe: str) -> None:
        self.mappe = Path(mappe)
        self.personer: dict[str, dict] = {}
        self.familier: dict[str, dict] = {}
        self.forslag: dict[str, dict] = {}
        self.afvist: set[str] = set()
        self.tjek: dict[str, dict] = {}   # pid -> {"wikitree": ts, "wikitree_rel": ts, "wikidata": ts, ...}
        self.indst: dict = {}
        self.log: list[dict] = []
        self.ver = 0
        self._indst_nyt = False

    # ---------------------------------------------------------------- gem / hent
    def load(self) -> None:
        self.mappe.mkdir(parents=True, exist_ok=True)
        d = laes_json(self.mappe / "stamtrae.json", {})
        self.personer = d.get("personer", {})
        self.familier = d.get("familier", {})
        self.forslag = d.get("forslag", {})
        self.afvist = set(d.get("afvist", []))
        self.tjek = d.get("tjek", {})
        self.log = d.get("log", [])
        self.ver = d.get("ver", 0)
        self.indst = laes_json(self.mappe / "indstillinger.json", {})
        self.indst.setdefault("rod", "")
        self.indst.setdefault("auto", True)
        self.indst.setdefault("kilder", {"wikitree": True, "wikidata": True})
        self.indst.setdefault("notify", [])
        self.indst.setdefault("kun_doede", True)
        self.indst.setdefault("min_score", 60)

    def data(self) -> dict:
        return {"personer": self.personer, "familier": self.familier, "forslag": self.forslag, "afvist": sorted(self.afvist),
                "tjek": self.tjek, "log": self.log[-300:], "ver": self.ver}

    def gem(self) -> None:
        self.ver += 1
        skriv_json(self.mappe / "stamtrae.json", self.data())
        if self._indst_nyt:
            self._indst_nyt = False
            self.gem_indst()

    def gem_indst(self) -> None:
        skriv_json(self.mappe / "indstillinger.json", self.indst)

    def kopi(self, grund: str) -> str:
        """Gem en kopi af hele træet (før import o.l.). De 15 nyeste beholdes."""
        k = self.mappe / "kopier"
        k.mkdir(parents=True, exist_ok=True)
        navn = time.strftime("%Y%m%d-%H%M%S") + "-" + "".join(c for c in grund if c.isalnum())[:20] + ".json"
        skriv_json(k / navn, self.data())
        for gammel in sorted(k.glob("*.json"))[:-15]:
            gammel.unlink(missing_ok=True)
        return navn

    def kopier(self) -> list[dict]:
        k = self.mappe / "kopier"
        ud = []
        for f in sorted(k.glob("*.json"), reverse=True) if k.exists() else []:
            d = laes_json(f, {})
            ud.append({"navn": f.name, "personer": len(d.get("personer", {})), "tid": f.stat().st_mtime})
        return ud

    def gendan(self, navn: str) -> bool:
        f = self.mappe / "kopier" / navn
        if "/" in navn or ".." in navn or not f.exists():
            return False
        d = laes_json(f, None)
        if not isinstance(d, dict):
            return False
        self.kopi("foer-gendan")
        self.personer, self.familier = d.get("personer", {}), d.get("familier", {})
        self.forslag, self.afvist = d.get("forslag", {}), set(d.get("afvist", []))
        self.tjek = d.get("tjek", {})
        self.log_tilfoej("", "Gendannede kopien " + navn)
        self.gem()
        return True

    def log_tilfoej(self, af: str, tekst: str) -> None:
        self.log.append({"t": int(time.time()), "af": af, "tekst": tekst})
        self.log = self.log[-300:]

    # ---------------------------------------------------------------- slægtskab
    def familier_som_barn(self, pid: str) -> list[dict]:
        return [f for f in self.familier.values() if pid in f.get("boern", [])]

    def familier_som_partner(self, pid: str) -> list[dict]:
        return [f for f in self.familier.values() if pid in f.get("partnere", [])]

    def foraeldre(self, pid: str) -> list[str]:
        ud: list[str] = []
        for f in self.familier_som_barn(pid):
            ud += [x for x in f.get("partnere", []) if x not in ud]
        return ud

    def far_mor(self, pid: str) -> tuple[str | None, str | None]:
        far = mor = None
        for x in self.foraeldre(pid):
            k = self.personer.get(x, {}).get("koen")
            if k == "M" and not far:
                far = x
            elif k == "K" and not mor:
                mor = x
        for x in self.foraeldre(pid):  # ukendt køn: fyld den tomme plads
            if x in (far, mor):
                continue
            if not far:
                far = x
            elif not mor:
                mor = x
        return far, mor

    def boern(self, pid: str) -> list[str]:
        ud: list[str] = []
        for f in self.familier_som_partner(pid):
            ud += [x for x in f.get("boern", []) if x not in ud]
        return ud

    def soeskende(self, pid: str) -> list[str]:
        ud: list[str] = []
        for f in self.familier_som_barn(pid):
            ud += [x for x in f.get("boern", []) if x != pid and x not in ud]
        return ud

    def partnere(self, pid: str) -> list[str]:
        ud: list[str] = []
        for f in self.familier_som_partner(pid):
            ud += [x for x in f.get("partnere", []) if x != pid and x not in ud]
        return ud

    def lever(self, pid: str) -> bool:
        """Lever personen (eller kan den gøre det)? Levende personer søges der ikke efter på nettet."""
        p = self.personer.get(pid, {})
        if p.get("lever") is True:
            return True
        if p.get("lever") is False or p.get("doed") or p.get("begravet"):
            return False
        a = aar((p.get("foedt") or {}).get("dato")) or aar((p.get("doebt") or {}).get("dato"))
        if a is not None:
            return a > date.today().year - 100
        # ukendt fødselsår: brug familiens årstal, hvis de med sikkerhed viser, at det er længe siden
        s = self.skoennet_aar(pid)
        if s is not None and s < date.today().year - 125:
            return False
        # ellers regnes oldeforældre og længere tilbage for døde
        return self.generation(pid) < 3

    def skoennet_aar(self, pid: str, dybde: int = 4) -> int | None:
        """Skønnet fødselsår ud fra den nærmeste familie (ca. 30 år mellem generationerne)."""
        sete, lag = {pid}, [(pid, 0)]
        for _ in range(dybde):
            nyt, fund = [], []
            for x, afst in lag:
                for andre, trin in ((self.foraeldre(x), -30), (self.boern(x), 30), (self.partnere(x), 0)):
                    for y in andre:
                        if y in sete or y not in self.personer:
                            continue
                        sete.add(y)
                        nyt.append((y, afst + trin))
                        q = self.personer[y]
                        a = aar((q.get("foedt") or {}).get("dato")) or aar((q.get("doebt") or {}).get("dato"))
                        if a is not None:
                            fund.append(a - (afst + trin))
            if fund:
                return round(sum(fund) / len(fund))
            lag = nyt
        return None

    def generation(self, pid: str) -> int:
        """Hvor mange generationer over roden personen er (0 hvis ikke en ane til roden)."""
        rod = self.indst.get("rod")
        if not rod or rod not in self.personer:
            return 0
        niveau, set_ = {rod: 0}, [rod]
        while set_:
            nye = []
            for x in set_:
                for f in self.foraeldre(x):
                    if f not in niveau:
                        niveau[f] = niveau[x] + 1
                        nye.append(f)
            set_ = nye
            if pid in niveau:
                return niveau[pid]
        return niveau.get(pid, 0)

    def beskriv(self, pid: str) -> dict:
        """Personen + forældrenes navne – bruges til at sammenligne med kilder."""
        p = self.personer.get(pid, {})
        far, mor = self.far_mor(pid)
        navn = lambda x: (self.personer.get(x, {}).get("fornavn", "") + " " + self.personer.get(x, {}).get("efternavn", "")).strip() if x else ""
        gift = [self.personer.get(x, {}).get("efternavn", "") for x in self.partnere(pid)] if p.get("koen") == "K" else []
        foedt = p.get("foedt") or p.get("doebt") or {}
        return {"fornavn": p.get("fornavn", ""), "efternavn": p.get("efternavn", ""), "koen": p.get("koen", ""),
                "foedt": foedt, "doed": p.get("doed") or p.get("begravet") or {}, "far": navn(far), "mor": navn(mor),
                "andre": [x for x in dict.fromkeys(gift) if x and x != p.get("efternavn")],
                "skoen": None if aar(foedt.get("dato")) else self.skoennet_aar(pid), "erhverv": p.get("erhverv", ""),
                "steder": [x for x in dict.fromkeys((p.get(k) or {}).get("sted", "") for k in HAENDELSE) if x]}

    def kendte_steder(self, pid: str) -> list[str]:
        """Steder hvor personen og den nærmeste familie vides at have været: fødesteder, dødssteder og sognene i deres kilder."""
        ud = []
        for x in dict.fromkeys([pid, *self.foraeldre(pid), *self.partnere(pid), *self.boern(pid), *self.soeskende(pid)]):
            p = self.personer.get(x) or {}
            ud += [(p.get(k) or {}).get("sted", "") for k in HAENDELSE] + [k.get("navn", "") for k in p.get("kilder") or []]
        return [x for x in dict.fromkeys(ud) if x]

    def familie(self, pid: str) -> list[dict]:
        """Den nærmeste familie med navn, fødselsår og rolle – bruges til at genkende en husstand."""
        ud = []
        far, mor = self.far_mor(pid)
        soeskende = [x for f in self.familier_som_barn(pid) for x in f.get("boern", []) if x != pid]
        for x, rolle in [*((y, {"M": "manden", "K": "hustruen"}.get(self.personer.get(y, {}).get("koen"), "ægtefællen")) for y in self.partnere(pid)), (far, "faderen"), (mor, "moderen"),
                         *((y, "barnet") for y in self.boern(pid)), *((y, "søskende") for y in soeskende)]:
            p = self.personer.get(x or "")
            if p and p.get("fornavn"):
                ud.append({"fornavn": p["fornavn"], "efternavn": p.get("efternavn", ""), "foedt": (p.get("foedt") or p.get("doebt") or {}).get("dato", ""), "rolle": rolle})
        return ud

    def _ligner(self, pid: str, person: dict) -> bool:
        """Er det efter alt at dømme den samme? (til personer der allerede står på den rigtige plads i familien)"""
        q = self.personer.get(pid, {})
        a, b = aar((q.get("foedt") or q.get("doebt") or {}).get("dato")), aar((person.get("foedt") or {}).get("dato"))
        return navn_lighed(q.get("fornavn", ""), person.get("fornavn", "")) >= 0.75 and (a is None or b is None or abs(a - b) <= 6)

    def paa_pladsen(self, pid: str, rolle: str) -> list[str]:
        """Dem der allerede står som far/mor/partner/barn til personen."""
        far, mor = self.far_mor(pid)
        return {"far": [far] if far else [], "mor": [mor] if mor else [], "foraelder": self.foraeldre(pid), "partner": self.partnere(pid), "barn": self.boern(pid)}.get(rolle, [])

    def find_ekstern(self, kilde: str, eid: str) -> str | None:
        for pid, p in self.personer.items():
            if (p.get("eksterne") or {}).get(kilde) == eid:
                return pid
        return None

    # ---------------------------------------------------------------- ændringer
    def ny_person(self, d: dict, af: str = "") -> str:
        pid = nyt_id()
        p = rens_person(d)
        p["oprettet"] = int(time.time())
        p["af"] = af
        self.personer[pid] = p
        if not self.indst.get("rod"):
            self.indst["rod"] = pid
            self._indst_nyt = True
        return pid

    def ret_person(self, pid: str, d: dict) -> bool:
        if pid not in self.personer:
            return False
        self.personer[pid] = rens_person(d, self.personer[pid])
        self.personer[pid]["aendret"] = int(time.time())
        self.tjek.pop(pid, None)  # nye oplysninger: søg igen
        return True

    def slet_person(self, pid: str) -> bool:
        if pid not in self.personer:
            return False
        del self.personer[pid]
        for fid in list(self.familier):
            f = self.familier[fid]
            f["partnere"] = [x for x in f.get("partnere", []) if x != pid]
            f["boern"] = [x for x in f.get("boern", []) if x != pid]
            if len(f["partnere"]) + len(f["boern"]) < 2:
                del self.familier[fid]
        for fid in list(self.forslag):
            if self.forslag[fid].get("til") == pid:
                del self.forslag[fid]
        self.tjek.pop(pid, None)
        if self.indst.get("rod") == pid:
            self.indst["rod"] = next(iter(self.personer), "")
            self._indst_nyt = True
        return True

    def tilknyt(self, pid: str, rolle: str, ny: str, anden_foraelder: str | None = None) -> None:
        """Gør `ny` til far/mor/foraelder/partner/barn af `pid`."""
        if pid == ny:
            return
        if rolle in ("far", "mor", "foraelder"):
            if ny in self.foraeldre(pid):
                return
            fams = self.familier_som_barn(pid)
            # findes der en familie med plads (højst 2 forældre)?
            for f in fams:
                if len(f.get("partnere", [])) < 2:
                    f.setdefault("partnere", []).append(ny)
                    self._saml_familier(f)
                    return
            if fams:  # begge pladser optaget – lav ikke en tredje forælder
                return
            # er `ny` allerede i en familie uden partner? (fx en enlig mor med andre børn) – så brug den
            for f in self.familier_som_partner(ny):
                if len(f.get("partnere", [])) == 1:
                    f.setdefault("boern", []).append(pid)
                    return
            self.familier[nyt_id()] = {"partnere": [ny], "boern": [pid]}
        elif rolle == "partner":
            if ny in self.partnere(pid):
                return
            for f in self.familier_som_partner(pid):  # en familie hvor pid står alene med børn
                if len(f.get("partnere", [])) == 1:
                    f["partnere"].append(ny)
                    return
            self.familier[nyt_id()] = {"partnere": [pid, ny], "boern": []}
        elif rolle == "barn":
            if ny in self.boern(pid):
                return
            fams = self.familier_som_partner(pid)
            valgt = None
            if anden_foraelder:
                valgt = next((f for f in fams if anden_foraelder in f.get("partnere", [])), None)
                if valgt is None:
                    valgt = next((f for f in fams if len(f.get("partnere", [])) == 1), None)
                    if valgt is not None:
                        valgt["partnere"].append(anden_foraelder)
            elif len(fams) == 1:
                valgt = fams[0]
            if valgt is None:
                valgt = {"partnere": [pid] + ([anden_foraelder] if anden_foraelder else []), "boern": []}
                self.familier[nyt_id()] = valgt
            # barnet må kun have én forældrefamilie med disse forældre
            if pid not in self.foraeldre(ny):
                valgt.setdefault("boern", []).append(ny)

    def fjern_relation(self, a: str, b: str) -> bool:
        """Fjern båndet mellem to personer (forælder/barn eller partnere)."""
        aendret = False
        for fid in list(self.familier):
            f = self.familier[fid]
            if a in f.get("partnere", []) and b in f.get("boern", []):
                f["boern"].remove(b); aendret = True
            elif b in f.get("partnere", []) and a in f.get("boern", []):
                f["boern"].remove(a); aendret = True
            elif a in f.get("partnere", []) and b in f.get("partnere", []):
                f["partnere"].remove(b); aendret = True
            if len(f.get("partnere", [])) + len(f.get("boern", [])) < 2:
                del self.familier[fid]
        return aendret

    def _saml_familier(self, f: dict) -> None:
        """Hvis to familier nu har samme forældrepar, slås de sammen."""
        par = sorted(f.get("partnere", []))
        if len(par) != 2:
            return
        ens = [k for k, g in self.familier.items() if sorted(g.get("partnere", [])) == par]
        if len(ens) < 2:
            return
        hoved = self.familier[ens[0]]
        for k in ens[1:]:
            g = self.familier.pop(k)
            for b in g.get("boern", []):
                if b not in hoved.setdefault("boern", []):
                    hoved["boern"].append(b)
            if not hoved.get("gift") and g.get("gift"):
                hoved["gift"] = g["gift"]

    def saet_gift(self, a: str, b: str, gift: dict) -> None:
        for f in self.familier_som_partner(a):
            if b in f.get("partnere", []):
                g = {"dato": norm_dato(gift.get("dato", "")), "sted": str(gift.get("sted", "")).strip()}
                if g["dato"] or g["sted"]:
                    f["gift"] = g
                else:
                    f.pop("gift", None)

    # ---------------------------------------------------------------- forslag
    @staticmethod
    def forslag_noegle(fs: dict) -> str:
        return f"{fs['type']}|{fs['til']}|{fs.get('rolle','')}|{fs['kilde']['navn']}|{fs['kilde'].get('id','')}"

    def tilfoej_forslag(self, fs: dict) -> bool:
        """Læg et forslag i køen, hvis det ikke er afvist eller allerede ligger der. Returnerer True hvis nyt."""
        n = self.forslag_noegle(fs)
        if n in self.afvist:
            return False
        for g in self.forslag.values():
            if self.forslag_noegle(g) == n:
                if g["status"] == "afventer" and fs.get("score", 0) > g.get("score", 0):
                    g.update({k: fs[k] for k in ("score", "grunde", "person", "familie", "vurderet") if k in fs})
                return False
        fs = dict(fs)
        fs["id"] = nyt_id()
        fs["status"] = "afventer"
        fs["fundet"] = int(time.time())
        self.forslag[fs["id"]] = fs
        return True

    def afventer(self) -> list[dict]:
        return [f for f in self.forslag.values() if f.get("status") == "afventer"]

    def afvis(self, fid: str, af: str) -> bool:
        fs = self.forslag.get(fid)
        if not fs or fs["status"] != "afventer":
            return False
        self.afvist.add(self.forslag_noegle(fs))
        del self.forslag[fid]
        self.log_tilfoej(af, f"Afviste forslag fra {fs['kilde']['navn']}: {fs['person'].get('fornavn','')} {fs['person'].get('efternavn','')}")
        return True

    def godkend(self, fid: str, af: str, rettet: dict | None = None) -> str | None:
        """Godkend et forslag. Returnerer id på den person der blev oprettet/opdateret."""
        fs = self.forslag.get(fid)
        if not fs or fs["status"] != "afventer" or fs["til"] not in self.personer:
            return None
        if fs["type"] == "gren":
            return self._godkend_gren(fs, af)
        data = dict(fs["person"])
        if rettet:
            data.update(rettet)
        kilde = fs["kilde"]
        k_link = {"navn": kilde["titel"] if kilde["navn"] == FT_KILDE and kilde.get("titel") else kilde["navn"] + (" – " + kilde["titel"] if kilde.get("titel") else ""), "url": kilde.get("url", "")}
        if fs["type"] == "omtale":
            pid = fs["til"]
            p = self.personer[pid]
            if k_link["url"] and k_link not in p.setdefault("kilder", []):
                p["kilder"].append(k_link)
            self.log_tilfoej(af, f"Tilføjede en omtale fra {kilde['navn']} til {p.get('fornavn','')} {p.get('efternavn','')}")
        elif fs["type"] == "ft":
            pid = fs["til"]
            self._godkend_ft(fs, data, af)
        elif fs["type"] == "match":
            pid = fs["til"]
            p = self.personer[pid]
            self._flet(pid, data, k_link)
            self.log_tilfoej(af, f"Godkendte at {p.get('fornavn','')} {p.get('efternavn','')} er samme person som på {kilde['navn']}")
        else:
            eid = (data.get("eksterne") or {}).get(kilde["navn"].lower())
            pid = self.find_ekstern(kilde["navn"].lower(), eid) if eid else None
            gem_kilde = [k_link] if k_link["url"] or kilde["navn"] == FT_KILDE else []
            if pid is None:
                staar = self.paa_pladsen(fs["til"], fs["rolle"])
                pid = next((x for x in staar if self._ligner(x, data)), None)
                if pid:  # er kommet ind fra en anden kilde i mellemtiden: samme person, så flet
                    self._flet(pid, data, gem_kilde[0] if gem_kilde else {})
                elif staar and fs["rolle"] in ("far", "mor"):
                    return None  # der står en anden – det må brugeren afgøre
            if pid is None:
                data["kilder"] = gem_kilde
                pid = self.ny_person(data, af)
            anden = None
            if fs["rolle"] == "barn" and fs.get("anden_foraelder"):
                anden = self.find_ekstern(kilde["navn"].lower(), fs["anden_foraelder"])
            self.tilknyt(fs["til"], fs["rolle"], pid, anden)
            if fs["rolle"] == "partner" and fs.get("gift"):
                self.saet_gift(fs["til"], pid, fs["gift"])
            t = self.personer[fs["til"]]
            self.log_tilfoej(af, f"Tilføjede {data.get('fornavn','')} {data.get('efternavn','')} som {ROLLE_TEKST.get(fs['rolle'], fs['rolle'])} til {t.get('fornavn','')} {t.get('efternavn','')} (fra {kilde['navn']})")
        fs["status"] = "godkendt"
        fs["af"] = af
        fs["godkendt_tid"] = int(time.time())
        fs["pid"] = pid
        self.ryd_overfloedige()
        # andre forslag om samme ting giver nu ikke mening
        for g in list(self.forslag.values()):
            if g is fs or g["status"] != "afventer":
                continue
            if fs["type"] == "match" and g["type"] == "match" and g["til"] == fs["til"] and g["kilde"]["navn"] == kilde["navn"]:
                del self.forslag[g["id"]]
            elif fs["type"] == "slaegtning" and g["til"] == fs["til"] and g.get("rolle") == fs["rolle"] and fs["rolle"] in ("far", "mor") and g["kilde"]["navn"] == kilde["navn"]:
                del self.forslag[g["id"]]
        # ryd op i gamle godkendte forslag
        gamle = sorted((g for g in self.forslag.values() if g["status"] == "godkendt"), key=lambda g: g.get("godkendt_tid", 0))
        for g in gamle[:-200]:
            del self.forslag[g["id"]]
        return pid

    # ---------------------------------------------------------------- fortryd en forkert kobling
    def kommet_via(self, pid: str, kilde: str) -> list[str]:
        """De personer der er kommet ind i træet, fordi pid blev koblet til kilden – og som ikke kendes fra andre steder.

        Går fra person til person, men aldrig igennem en du selv har lagt ind, eller en der har andre kilder, foto eller noter.
        """
        k = kilde.lower()

        def kun_herfra(x: str) -> bool:
            p = self.personer[x]
            return bool((p.get("eksterne") or {}).get(k)) and not p.get("foto") and not p.get("noter") and set(p.get("eksterne") or {}) <= {k} \
                and bool(p.get("kilder")) and all(q.get("navn", "").lower().startswith(k) for q in p["kilder"])
        ud, lag, sete = [], [pid], {pid}
        while lag:
            nyt = []
            for x in lag:
                for y in self.foraeldre(x) + self.partnere(x) + self.boern(x) + self.soeskende(x):
                    if y in sete or y == self.indst.get("rod"):
                        continue
                    sete.add(y)
                    if kun_herfra(y):
                        ud.append(y)
                        nyt.append(y)
            lag = nyt
        return ud

    def afkobl(self, pid: str, kilde: str, slet: list[str], af: str) -> int:
        """Fjern koblingen til en kilde, slet de personer der kom med den, og sørg for at fundet ikke bliver foreslået igen."""
        k, p = kilde.lower(), self.personer[pid]
        eid = (p.get("eksterne") or {}).pop(k, "")
        navn = next((q["navn"].split(" –")[0] for q in p.get("kilder") or [] if q.get("navn", "").lower().startswith(k)), kilde)
        p["kilder"] = [q for q in p.get("kilder") or [] if not q.get("navn", "").lower().startswith(k)]
        for x in slet:
            q = self.personer.get(x)
            if q and x != pid:
                self.log_tilfoej(af, f"Slettede {q.get('fornavn', '')} {q.get('efternavn', '')} (kom fra en forkert kobling til {navn})")
                self.slet_person(x)
        for g in list(self.forslag.values()):
            if g["status"] == "afventer" and g["til"] == pid and g["kilde"]["navn"].lower() == k:
                if g["type"] == "match":
                    self.afvist.add(self.forslag_noegle(g))
                del self.forslag[g["id"]]
        if eid:
            self.afvist.add(self.forslag_noegle({"type": "match", "til": pid, "rolle": "", "kilde": {"navn": navn, "id": eid}}))
        for n in (k, k + "_rel"):
            self.tjek.setdefault(pid, {}).pop(n, None)
        self.log_tilfoej(af, f"Fjernede koblingen mellem {p.get('fornavn', '')} {p.get('efternavn', '')} og {navn}")
        return len(slet)

    def _flet(self, pid: str, data: dict, k_link: dict) -> None:
        """Læg oplysninger fra en kilde ind på en person. Kun tomme felter udfyldes."""
        p = self.personer[pid]
        for k, v in rens_person(data).items():
            if k == "eksterne":
                for a, b in v.items():
                    p.setdefault("eksterne", {})[a] = b
                    self.tjek.setdefault(pid, {}).pop(a + "_rel", None)
            elif k == "kilder":
                continue
            elif not p.get(k) and v not in (None, "", {}, []):
                p[k] = v
        if (k_link.get("url") or k_link.get("navn", "").startswith(FT_KILDE)) and k_link not in p.setdefault("kilder", []):
            p["kilder"].append(k_link)

    def _godkend_ft(self, fs: dict, data: dict, af: str) -> None:
        """Personen er fundet i en folketælling: gem den som kilde, udfyld det tomme, og foreslå resten af husstanden."""
        pid, hus = fs["til"], fs.get("husstand") or []
        p, titel = self.personer[pid], fs["kilde"].get("titel", FT_KILDE)
        mig = next((h for h in hus if h.get("mig")), {})
        om = ", ".join(x for x in (f"{mig['alder']} år" if str(mig.get("alder", "")).isdigit() else mig.get("alder", ""), mig.get("civil", ""), mig.get("stilling", ""), mig.get("erhverv", "")) if x)
        self._flet(pid, {k: v for k, v in data.items() if k in ("foedt", "erhverv", "koen")}, {"navn": f"{titel}" + (f" – {om}" if om else ""), "url": ""})
        if data.get("foedt", {}).get("sted") and p.get("foedt") and not p["foedt"].get("sted"):
            p["foedt"]["sted"] = data["foedt"]["sted"]
        for i, (rolle, h, hvorfor) in enumerate(slaegt_i_husstanden(hus)):
            ny = til_person(h, rolle, fs.get("sogn", ""))
            staar = self.paa_pladsen(pid, rolle)
            if any(self._ligner(x, ny) for x in staar) or (rolle in ("far", "mor") and staar):
                continue
            if any(g["status"] == "afventer" and g["type"] == "slaegtning" and g["til"] == pid and g.get("rolle") == rolle
                   and navn_lighed(g["person"].get("fornavn", ""), ny["fornavn"]) >= 0.75 for g in self.forslag.values()):
                continue
            self.tilfoej_forslag({"type": "slaegtning", "til": pid, "rolle": rolle, "person": ny, "kilde": {"navn": FT_KILDE, "id": f"{fs['kilde']['id']}-{i}", "url": "", "titel": titel},
                                  "score": 75 if hvorfor.startswith("⚠") else 85, "grunde": ["samme husstand", hvorfor]})
        self.log_tilfoej(af, f"Fandt {p.get('fornavn','')} {p.get('efternavn','')} i {titel.replace(FT_KILDE, 'folketællingen')}")

    def _godkend_gren(self, fs: dict, af: str) -> str:
        """Læg en hel gren (alle aner fundet ét sted) ind på én gang.

        Findes forælderen allerede i træet og ligner, kobles de sammen. Står der en anden, stopper grenen dér, så intet overskrives.
        """
        kn = fs["kilde"]["navn"].lower()
        nye = koblet = stoppet = 0
        mulige = {x["id"]: x for x in fs.get("personer") or []}
        plads = {fs["kilde"]["id"]: fs["til"]}
        self.personer[fs["til"]].setdefault("eksterne", {}).setdefault(kn, fs["kilde"]["id"])
        for barn, rolle, foraelder in fs.get("baand") or []:  # yngste først
            if barn not in plads or foraelder not in mulige:
                continue
            bpid, x = plads[barn], mulige[foraelder]
            if bpid not in self.personer:
                continue
            link = {"navn": fs["kilde"]["navn"], "url": x.get("url", "")}
            pid = self.find_ekstern(kn, foraelder)
            har = dict(zip(("far", "mor"), self.far_mor(bpid))).get(rolle)
            if har and har != pid:
                if pid is None and score_match(self.beskriv(har), x["person"])[0] >= 50 and not (self.personer[har].get("eksterne") or {}).get(kn):
                    self._flet(har, x["person"], link)
                    koblet += 1
                    plads[foraelder] = har
                else:
                    stoppet += 1
                continue
            if pid is None:
                if len(self.foraeldre(bpid)) >= 2:
                    stoppet += 1
                    continue
                pid = self.ny_person({**x["person"], "kilder": [link]}, af)
                nye += 1
            self.tilknyt(bpid, rolle, pid)
            plads[foraelder] = pid
        t = self.personer[fs["til"]]
        self.log_tilfoej(af, f"Tilføjede en hel gren til {t.get('fornavn','')} {t.get('efternavn','')} fra {fs['kilde']['navn']}: {nye} nye personer"
                             + (f", {koblet} koblet sammen" if koblet else "") + (f", {stoppet} sprunget over, fordi der stod en anden" if stoppet else ""))
        for k in ("personer", "baand"):  # fylder kun op, når den er brugt
            fs.pop(k, None)
        fs.update({"status": "godkendt", "af": af, "godkendt_tid": int(time.time()), "pid": fs["til"], "nye": nye, "koblet": koblet, "stoppet": stoppet})
        self.ryd_overfloedige()
        return fs["til"]

    def ryd_overfloedige(self) -> None:
        """Fjern ventende forslag om slægtninge der allerede er kommet ind på den plads."""
        for g in list(self.forslag.values()):
            if g["status"] != "afventer" or g["type"] not in ("slaegtning", "match"):
                continue
            if g["type"] == "match":
                if ((self.personer.get(g["til"]) or {}).get("eksterne") or {}).get(g["kilde"]["navn"].lower()) == g["kilde"].get("id"):
                    del self.forslag[g["id"]]
                continue
            pid = self.find_ekstern(g["kilde"]["navn"].lower(), g["kilde"].get("id", ""))
            if pid and pid in self.foraeldre(g["til"]) + self.partnere(g["til"]) + self.boern(g["til"]):
                del self.forslag[g["id"]]

    # ---------------------------------------------------------------- til appen
    def til_app(self) -> dict:
        return {"personer": self.personer, "familier": self.familier,
                "forslag": [self._til_visning(f) for f in self.forslag.values()],
                "rod": self.indst.get("rod", ""), "ver": self.ver, "log": self.log[-100:], "ignoreret": self.indst.get("ignoreret", [])}

    @staticmethod
    def _til_visning(f: dict) -> dict:
        """En gren sendes til appen som en kort liste af navne i stedet for alle oplysninger."""
        if f.get("type") != "gren" or "personer" not in f:
            return f
        d = {k: v for k, v in f.items() if k not in ("personer", "baand")}
        d["antal"] = len(f["personer"])
        d["liste"] = [{"navn": f"{x['person'].get('fornavn','')} {x['person'].get('efternavn','')}".strip(), "gen": x.get("gen", 0), "url": x.get("url", ""),
                       "foedt": aar((x["person"].get("foedt") or {}).get("dato")), "doed": aar((x["person"].get("doed") or {}).get("dato"))}
                      for x in f["personer"]]
        return d


ROLLE_TEKST = {"far": "far", "mor": "mor", "foraelder": "forælder", "partner": "partner", "barn": "barn"}
