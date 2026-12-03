"""GEDCOM ind og ud – standardformatet som MyHeritage, Geni, Ancestry, FamilySearch, Legacy m.fl. kan gemme og læse."""

from __future__ import annotations

import re
import time

from .data import nyt_id, rens_person
from .hjaelp import norm_dato, til_gedcom_dato

_HAEND = {"BIRT": "foedt", "DEAT": "doed", "CHR": "doebt", "BAPM": "doebt", "BURI": "begravet"}


def _linjer(tekst: str):
    for raa in tekst.splitlines():
        raa = raa.strip().lstrip("﻿")
        m = re.match(r"^(\d+)\s+(@[^@]+@\s+)?(\S+)(?:\s(.*))?$", raa)
        if m:
            yield int(m[1]), (m[2] or "").strip(), m[3].upper(), (m[4] or "")


def _afkod(data: bytes) -> str:
    for kode in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(kode)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def laes(data: bytes) -> tuple[dict, dict]:
    """GEDCOM → (personer, familier) med nye id'er."""
    tekst = _afkod(data)
    poster: list[tuple[str, str, list]] = []  # (type, xref, [(niveau, tag, vaerdi)])
    for niv, xref, tag, val in _linjer(tekst):
        if niv == 0:
            poster.append((tag, xref, []))
        elif poster:
            poster[-1][2].append((niv, tag, val))
    xmap: dict[str, str] = {}
    personer: dict[str, dict] = {}
    familier: dict[str, dict] = {}
    for typ, xref, linjer in poster:
        if typ == "INDI":
            pid = nyt_id()
            xmap[xref] = pid
            personer[pid] = _person(linjer)
    for typ, xref, linjer in poster:
        if typ != "FAM":
            continue
        f = {"partnere": [], "boern": []}
        haend = None
        for niv, tag, val in linjer:
            if niv == 1:
                haend = None
                if tag in ("HUSB", "WIFE") and val in xmap and xmap[val] not in f["partnere"]:
                    f["partnere"].append(xmap[val])
                elif tag == "CHIL" and val in xmap and xmap[val] not in f["boern"]:
                    f["boern"].append(xmap[val])
                elif tag == "MARR":
                    haend = f.setdefault("gift", {"dato": "", "sted": ""})
            elif niv == 2 and haend is not None:
                if tag == "DATE":
                    haend["dato"] = norm_dato(val)
                elif tag == "PLAC":
                    haend["sted"] = val.strip()
        if len(f["partnere"]) + len(f["boern"]) >= 2:
            familier[nyt_id()] = f
    return personer, familier


def _person(linjer: list) -> dict:
    d: dict = {"fornavn": "", "efternavn": "", "noter": "", "kilder": []}
    haend = None
    i_navn = False
    noter: list[str] = []
    for niv, tag, val in linjer:
        if niv == 1:
            haend, i_navn = None, False
            if tag == "NAME" and not d["fornavn"] and not d["efternavn"]:
                i_navn = True
                m = re.match(r"^(.*?)/(.*?)/(.*)$", val)
                if m:
                    d["fornavn"] = (m[1] + " " + m[3]).strip()
                    d["efternavn"] = m[2].strip()
                else:
                    dele = val.split()
                    d["fornavn"] = " ".join(dele[:-1]) if len(dele) > 1 else val
                    d["efternavn"] = dele[-1] if len(dele) > 1 else ""
            elif tag == "SEX":
                d["koen"] = {"M": "M", "F": "K"}.get(val.strip().upper()[:1], "")
            elif tag in _HAEND:
                haend = d.setdefault(_HAEND[tag], {"dato": "", "sted": ""})
            elif tag == "OCCU":
                d["erhverv"] = (d.get("erhverv", "") + ", " + val).strip(", ") if val else d.get("erhverv", "")
            elif tag == "NOTE" and val and not val.startswith("@"):
                noter.append(val)
            elif tag == "SOUR" and val and not val.startswith("@"):
                d["kilder"].append({"navn": val[:200], "url": ""})
            elif tag == "_UID" or tag == "REFN":
                pass
        elif niv == 2:
            if i_navn and tag == "GIVN" and not d["fornavn"]:
                d["fornavn"] = val
            elif i_navn and tag == "SURN" and not d["efternavn"]:
                d["efternavn"] = val
            elif haend is not None and tag == "DATE":
                haend["dato"] = norm_dato(val)
            elif haend is not None and tag == "PLAC":
                haend["sted"] = val.strip()
            elif tag in ("CONC", "CONT") and noter:
                noter[-1] += ("\n" if tag == "CONT" else "") + val
    d["noter"] = "\n\n".join(noter)
    if "doed" in d or "begravet" in d:
        d["lever"] = False
    p = rens_person(d)
    p["oprettet"] = int(time.time())
    p["af"] = "GEDCOM"
    return p


def skriv(personer: dict, familier: dict) -> str:
    ud = ["0 HEAD", "1 SOUR Stamtrae", "2 NAME Stamtræ (Home Assistant)", "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED",
          "1 CHAR UTF-8", "1 LANG Danish", "1 DATE " + til_gedcom_dato(time.strftime("%Y-%m-%d"))]
    pxref = {pid: f"@I{i + 1}@" for i, pid in enumerate(personer)}
    fxref = {fid: f"@F{i + 1}@" for i, fid in enumerate(familier)}

    def tekst(niv: int, tag: str, val: str) -> None:
        dele = str(val).split("\n")
        ud.append(f"{niv} {tag} {dele[0]}".rstrip())
        for d in dele[1:]:
            ud.append(f"{niv + 1} CONT {d}".rstrip())

    for pid, p in personer.items():
        ud.append(f"0 {pxref[pid]} INDI")
        ud.append(f"1 NAME {p.get('fornavn', '')} /{p.get('efternavn', '')}/".strip())
        if p.get("fornavn"):
            ud.append(f"2 GIVN {p['fornavn']}")
        if p.get("efternavn"):
            ud.append(f"2 SURN {p['efternavn']}")
        if p.get("koen"):
            ud.append("1 SEX " + ("M" if p["koen"] == "M" else "F"))
        for felt, tag in (("foedt", "BIRT"), ("doebt", "CHR"), ("doed", "DEAT"), ("begravet", "BURI")):
            h = p.get(felt)
            if h:
                ud.append(f"1 {tag}")
                if h.get("dato"):
                    ud.append("2 DATE " + til_gedcom_dato(h["dato"]))
                if h.get("sted"):
                    ud.append("2 PLAC " + h["sted"])
        if p.get("erhverv"):
            ud.append("1 OCCU " + p["erhverv"])
        if p.get("noter"):
            tekst(1, "NOTE", p["noter"])
        for k in p.get("kilder") or []:
            ud.append("1 SOUR " + (k.get("navn") or k.get("url") or ""))
            if k.get("url"):
                ud.append("2 PAGE " + k["url"])
        for fid, f in familier.items():
            if pid in f.get("boern", []):
                ud.append(f"1 FAMC {fxref[fid]}")
            if pid in f.get("partnere", []):
                ud.append(f"1 FAMS {fxref[fid]}")
    for fid, f in familier.items():
        ud.append(f"0 {fxref[fid]} FAM")
        par = [x for x in f.get("partnere", []) if x in personer]
        mand = [x for x in par if personer[x].get("koen") == "M"]
        kvinde = [x for x in par if personer[x].get("koen") == "K"]
        rest = [x for x in par if x not in mand and x not in kvinde]
        for x in (mand + rest)[:1]:
            ud.append(f"1 HUSB {pxref[x]}")
        for x in (kvinde + [r for r in rest if r not in (mand + rest)[:1]])[:1]:
            ud.append(f"1 WIFE {pxref[x]}")
        for b in f.get("boern", []):
            if b in personer:
                ud.append(f"1 CHIL {pxref[b]}")
        g = f.get("gift")
        if g:
            ud.append("1 MARR")
            if g.get("dato"):
                ud.append("2 DATE " + til_gedcom_dato(g["dato"]))
            if g.get("sted"):
                ud.append("2 PLAC " + g["sted"])
    ud.append("0 TRLR")
    return "\n".join(ud) + "\n"
