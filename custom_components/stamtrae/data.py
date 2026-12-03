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

from .hjaelp import aar, norm_dato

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
        # ukendt fødselsår: oldeforældre og længere tilbage regnes for døde
        return self.generation(pid) < 3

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
        return {"fornavn": p.get("fornavn", ""), "efternavn": p.get("efternavn", ""), "koen": p.get("koen", ""),
                "foedt": p.get("foedt") or p.get("doebt") or {}, "doed": p.get("doed") or p.get("begravet") or {}, "far": navn(far), "mor": navn(mor)}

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
            self.gem_indst()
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
            self.gem_indst()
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
                    g.update({k: fs[k] for k in ("score", "grunde", "person") if k in fs})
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
        data = dict(fs["person"])
        if rettet:
            data.update(rettet)
        kilde = fs["kilde"]
        k_link = {"navn": kilde["navn"] + (" – " + kilde["titel"] if kilde.get("titel") else ""), "url": kilde.get("url", "")}
        if fs["type"] == "match":
            pid = fs["til"]
            p = self.personer[pid]
            for k, v in rens_person(data).items():
                if k == "eksterne":
                    p.setdefault("eksterne", {}).update(v)
                elif k == "kilder":
                    continue
                elif not p.get(k) and v not in (None, "", {}, []):
                    p[k] = v  # udfyld kun tomme felter
            if k_link["url"] and k_link not in p.setdefault("kilder", []):
                p["kilder"].append(k_link)
            self.tjek.setdefault(pid, {}).pop(kilde["navn"].lower() + "_rel", None)
            self.log_tilfoej(af, f"Godkendte at {p.get('fornavn','')} {p.get('efternavn','')} er samme person som på {kilde['navn']}")
        else:
            eid = (data.get("eksterne") or {}).get(kilde["navn"].lower())
            pid = self.find_ekstern(kilde["navn"].lower(), eid) if eid else None
            if pid is None:
                data["kilder"] = [k_link] if k_link["url"] else []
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

    # ---------------------------------------------------------------- til appen
    def til_app(self) -> dict:
        return {"personer": self.personer, "familier": self.familier,
                "forslag": [f for f in self.forslag.values()],
                "rod": self.indst.get("rod", ""), "ver": self.ver, "log": self.log[-100:]}


ROLLE_TEKST = {"far": "far", "mor": "mor", "foraelder": "forælder", "partner": "partner", "barn": "barn"}
