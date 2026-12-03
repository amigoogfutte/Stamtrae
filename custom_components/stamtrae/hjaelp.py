"""Små hjælpere til datoer og navne (ingen Home Assistant-afhængigheder, så de kan testes alene)."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher

MAANEDER = ["januar", "februar", "marts", "april", "maj", "juni", "juli", "august", "september", "oktober", "november", "december"]
_GED_MDR = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
_PRAEFIKS = {"ca.": "ca. ", "ca": "ca. ", "omkring": "ca. ", "abt": "ca. ", "est": "ca. ", "cal": "ca. ",
             "før": "før ", "bef": "før ", "efter": "efter ", "aft": "efter "}


def norm_dato(tekst) -> str:
    """Gør en dato ensartet: 'YYYY-MM-DD', 'YYYY-MM' eller 'YYYY', evt. med 'ca. ', 'før ' eller 'efter ' foran.

    Forstår fx '1850', '2/3-1850', '2.3.1850', '2. marts 1850', '1850-03-02', 'ca. 1850', 'ABT 1850', '2 MAR 1850'.
    Kan datoen ikke forstås, gemmes teksten som den er.
    """
    if tekst is None:
        return ""
    t = str(tekst).strip()
    if not t:
        return ""
    praef = ""
    lav = t.lower()
    for k, v in _PRAEFIKS.items():
        if lav.startswith(k + " ") or lav == k:
            praef = v
            t = t[len(k):].strip()
            lav = t.lower()
            break
    # WikiTree: 1850-00-00 / 1850-03-00
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", t)
    if m:
        a, md, d = int(m[1]), int(m[2]), int(m[3])
        if a == 0:
            return ""
        if md == 0:
            return f"{praef}{a:04d}"
        if d == 0:
            return f"{praef}{a:04d}-{md:02d}"
        return f"{praef}{a:04d}-{md:02d}-{d:02d}"
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", t)
    if m:
        return f"{praef}{int(m[1]):04d}-{int(m[2]):02d}"
    m = re.fullmatch(r"(\d{4})", t)
    if m:
        return f"{praef}{m[1]}"
    m = re.fullmatch(r"(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})", t)
    if m:
        d, md, a = int(m[1]), int(m[2]), int(m[3])
        if 1 <= md <= 12 and 1 <= d <= 31:
            return f"{praef}{a:04d}-{md:02d}-{d:02d}"
    m = re.fullmatch(r"(\d{1,2})\.?\s+([a-zæøå]+)\.?\s+(\d{4})", lav)
    if m:
        md = _maaned(m[2])
        if md:
            return f"{praef}{int(m[3]):04d}-{md:02d}-{int(m[1]):02d}"
    m = re.fullmatch(r"([a-zæøå]+)\.?\s+(\d{4})", lav)
    if m:
        md = _maaned(m[1])
        if md:
            return f"{praef}{int(m[2]):04d}-{md:02d}"
    return praef + t


def _maaned(n: str) -> int:
    n = n.lower().strip(".")
    for i, navn in enumerate(MAANEDER):
        if navn.startswith(n[:3]) and len(n) >= 3:
            return i + 1
    for i, g in enumerate(_GED_MDR):
        if n.upper() == g:
            return i + 1
    if n in ("okt", "oct"):
        return 10
    if n in ("maj", "may"):
        return 5
    return 0


def aar(dato) -> int | None:
    """Årstallet i en dato, eller None."""
    if not dato:
        return None
    m = re.search(r"(\d{4})", str(dato))
    return int(m[1]) if m else None


def til_gedcom_dato(dato: str) -> str:
    d = norm_dato(dato)
    if not d:
        return ""
    praef = ""
    for k, v in (("ca. ", "ABT "), ("før ", "BEF "), ("efter ", "AFT ")):
        if d.startswith(k):
            praef, d = v, d[len(k):]
    m = re.fullmatch(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", d)
    if not m:
        return praef + d
    dele = []
    if m[3]:
        dele.append(str(int(m[3])))
    if m[2]:
        dele.append(_GED_MDR[int(m[2]) - 1])
    dele.append(m[1])
    return praef + " ".join(dele)


# ------------------------------------------------------------------ navne

_ERSTAT = [("aa", "å"), ("ae", "æ"), ("oe", "ø"), ("ö", "ø"), ("ä", "æ"), ("ü", "y"), ("ph", "f"), ("ch", "k"), ("c", "k"),
           ("th", "t"), ("w", "v"), ("z", "s"), ("q", "k"), ("x", "ks"), ("ii", "i"), ("ie", "i"), ("y", "i")]


def norm_navn(navn: str) -> str:
    """Navn i en form hvor stavevarianter ligner hinanden (Christen/Kristen, Jørgen/Jörgen, Aage/Åge, Pedersen/Petersen …)."""
    n = (navn or "").lower().strip()
    n = "".join(c for c in unicodedata.normalize("NFC", n) if c.isalpha() or c in " -")
    for a, b in _ERSTAT:
        n = n.replace(a, b)
    n = re.sub(r"(.)\1+", r"\1", n)  # dobbeltbogstaver
    n = n.replace("dt", "t").replace("d ", "t ").replace("-", " ")
    n = re.sub(r"(sen|søn|sön|son|ssøn)\b", "sen", n)  # patronymer
    n = re.sub(r"(datter|dater|dotter|dottir)\b", "dater", n)
    n = n.replace("pedersen", "petersen")
    return " ".join(n.split())


def navn_lighed(a: str, b: str) -> float:
    """0–1: hvor godt to navne passer. Ét fælles fornavn tæller meget (folk brugte ofte kun ét af fornavnene)."""
    na, nb = norm_navn(a), norm_navn(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = set(na.split()), set(nb.split())
    faelles = ta & tb
    hel = SequenceMatcher(None, na, nb).ratio()
    if faelles:
        return max(hel, 0.75 + 0.25 * len(faelles) / max(len(ta), len(tb)))
    # sammenlign bedste ordpar
    bedst = max(SequenceMatcher(None, x, y).ratio() for x in ta for y in tb)
    return max(hel, bedst * 0.9)


def score_match(mine: dict, deres: dict) -> tuple[int, list[str]]:
    """Hvor sikker (0–100) er det, at to personbeskrivelser er samme person? Returnerer også begrundelser.

    mine/deres: {fornavn, efternavn, koen, foedt:{dato,sted}, doed:{dato,sted}, far, mor} (far/mor er navne)
    """
    grunde: list[str] = []
    fn = navn_lighed(mine.get("fornavn", ""), deres.get("fornavn", ""))
    en_a, en_b = mine.get("efternavn", ""), deres.get("efternavn", "")
    en = navn_lighed(en_a, en_b) if en_a and en_b else 0.6
    if fn < 0.6:
        return 0, ["fornavn passer ikke"]
    point = fn * 30 + en * 20
    if fn >= 0.95 and en >= 0.95:
        grunde.append("navnet passer")
    elif fn >= 0.75:
        grunde.append("navnet ligner")
    ka, kb = mine.get("koen"), deres.get("koen")
    if ka and kb and ka != kb:
        return 0, ["køn passer ikke"]

    def aar_point(felt: str, tekst: str, maks: float) -> float:
        a = aar((mine.get(felt) or {}).get("dato"))
        b = aar((deres.get(felt) or {}).get("dato"))
        if a is None or b is None:
            return maks * 0.35
        diff = abs(a - b)
        if diff == 0:
            grunde.append(f"{tekst} {a} passer")
            return maks
        if diff <= 2:
            grunde.append(f"{tekst} næsten ens ({a}/{b})")
            return maks * 0.75
        if diff <= 5:
            return maks * 0.3
        return -maks  # klart forskellige år
    point += aar_point("foedt", "fødselsår", 25)
    point += aar_point("doed", "dødsår", 10)

    def sted_point(felt: str, maks: float) -> float:
        a = norm_navn((mine.get(felt) or {}).get("sted", ""))
        b = norm_navn((deres.get(felt) or {}).get("sted", ""))
        if not a or not b:
            return maks * 0.3
        ta = set(re.split(r"[ ,]+", a)) - {"", "sogn", "denmark", "danmark", "amt", "herred"}
        tb = set(re.split(r"[ ,]+", b)) - {"", "sogn", "denmark", "danmark", "amt", "herred"}
        if ta & tb:
            grunde.append("stedet passer")
            return maks
        return 0
    point += sted_point("foedt", 10)
    for rolle, tekst in (("far", "faderens navn"), ("mor", "moderens navn")):
        a, b = mine.get(rolle), deres.get(rolle)
        if a and b:
            l = navn_lighed(a, b)
            if l >= 0.75:
                point += 5
                grunde.append(f"{tekst} passer")
            else:
                point -= 8
    return max(0, min(100, round(point))), grunde
