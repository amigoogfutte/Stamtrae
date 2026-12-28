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


# Fornavne der i kirkebøger og folketællinger blev brugt i flæng om samme person. Det første navn i gruppen er "hovednavnet".
_GRUPPER = """
kristen christen kresten chresten kristian christian krestian chr kr
niels nils nels nicolai nikolaj nikolai
peder peter per petter peiter pedr
hans johannes johan johann john
jens jes
jørgen jürgen georg jörgen
søren severin sören
lars laurits laust lauritz laurids lauritz lavrids lauri
mads mathias matthias mathies mattis
rasmus erasmus
anders andreas
ole oluf olaf olav oluff ol
poul povl paul povel paulus
knud knut canute
jakob jacob
karl carl
frederik fredrik friedrich friderich
vilhelm wilhelm
mikkel michael michel mikael
morten martin
thomas tomas
jeppe jep jacob
iver ivar iffuer
gregers gregorius
bertel berthel bertil
ane anne anna ana
maren marie maria mari marn
karen karn kathrine cathrine katrine catharina katharina trine cathrina
kirsten kirstine christine kristine kirstin stine christina
johanne johanna hanne
mette margrethe margrete margaretha margareta grethe
dorthe dorthea dorte dorothea
birthe birgitte berthe berte birte bertha
sidsel cecilie zidsel sidse cecilia
inger ingeborg inge
elisabeth lisbeth else elsebeth elsa lise ellisabeth
magdalene malene lene magdalena
abelone apollone apelone
sofie sophie sophia zofie
karoline caroline line
vilhelmine wilhelmine mine
bodil boel bodild
ellen helene elene helena
gertrud giertrud gjertrud
"""


def _enkel(o: str) -> str:
    """Et ord uden endelser og dobbeltbogstaver, så stavevarianter falder sammen."""
    return norm_navn(o)


_KANON: dict[str, str] = {}
_ALTERNATIVER: dict[str, list[str]] = {}
for _linje in _GRUPPER.strip().splitlines():
    _ord = _linje.split()
    for _o in _ord:
        _KANON.setdefault(_enkel(_o), _enkel(_ord[0]))
        _ALTERNATIVER.setdefault(_enkel(_o), [x for x in _ord if x != _o and len(x) > 2])


_HOVEDNAVNE = set(_KANON.values())


def kanon(o: str) -> str:
    """Hovednavnet for et fornavn (Christen, Kresten og Christian → samme)."""
    e = _enkel(o)
    return _KANON.get(e, e)


def patronym(navn: str) -> str:
    """Fornavnet bag et -sen/-datter-navn: Pedersen, Petersen og Pedersdatter → samme. '' hvis det ikke er sådan et navn."""
    n = norm_navn(navn).split()
    if not n:
        return ""
    m = re.fullmatch(r"(.{2,}?)s?(sen|dater)", n[-1])
    if not m:
        return ""
    return _KANON.get(m[1] + "s") or _KANON.get(m[1], m[1])  # Nielsen → niel(s), Pedersen → peder


def _initialer(navn: str) -> list[str]:
    """['h', 'c'] for »H.C.« og »H. C.«, ellers []."""
    dele = [x for x in re.split(r"[.\s]+", navn.lower().strip()) if x]
    return dele if dele and all(len(x) == 1 for x in dele) else []


def navn_lighed(a: str, b: str) -> float:
    """0–1: hvor godt to navne passer. Ét fælles fornavn tæller meget (folk brugte ofte kun ét af fornavnene)."""
    na, nb = norm_navn(a), norm_navn(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ia, ib = _initialer(a), _initialer(b)
    if ia or ib:  # H.C. og Hans Christian
        x, y = ia or [o[0] for o in a.lower().split()], ib or [o[0] for o in b.lower().split()]
        return 0.8 if x == y and len(x) > 1 else 0.6 if x[0] == y[0] else 0.0
    pa, pb = patronym(a), patronym(b)
    if pa and pa == pb and len(na.split()) == len(nb.split()) == 1:
        return 0.95  # Pedersen / Pedersdatter / Petersen
    if pa in _HOVEDNAVNE and pb in _HOVEDNAVNE and pa != pb:
        return 0.4   # Hansen / Jensen ligner hinanden, men er to forskellige navne
    hel = SequenceMatcher(None, na, nb).ratio()
    ta, tb = set(na.split()), set(nb.split())
    faelles = ta & tb
    if faelles:
        return max(hel, 0.75 + 0.25 * len(faelles) / max(len(ta), len(tb)))
    ka, kb = {_KANON.get(x, x) for x in ta}, {_KANON.get(x, x) for x in tb}
    if ka & kb:  # samme navn i en anden form (Kirsten / Christine)
        return max(hel, 0.7 + 0.22 * len(ka & kb) / max(len(ka), len(kb)))
    if ta <= _KANON.keys() and tb <= _KANON.keys():
        return 0.5  # to kendte, forskellige navne (Maren / Karen)
    # sammenlign bedste ordpar
    bedst = max(SequenceMatcher(None, x, y).ratio() for x in ta for y in tb)
    return max(hel, bedst * 0.9)


_ALMINDELIGE = {kanon(x) for x in ("jens", "niels", "hans", "peder", "søren", "lars", "anders", "rasmus", "kristen", "jørgen", "ole", "poul", "mads", "morten", "knud",
                                   "ane", "maren", "karen", "kirsten", "johanne", "mette", "dorthe", "birthe", "inger", "elisabeth", "sidsel", "ellen")}


def almindeligt_navn(fornavn: str, efternavn: str) -> bool:
    """Jens Pedersen o.l.: så mange hed det samme, at navn og årstal ikke er nok."""
    dele = (fornavn or "").split()
    return len(dele) == 1 and kanon(dele[0]) in _ALMINDELIGE and patronym(efternavn) in _ALMINDELIGE


_OGSAA_HYPPIGE = {kanon(x) for x in ("marie", "anna", "kristine", "kristian", "peter", "johan")}


def genkend(m: dict, d: dict, rolle: str) -> int:
    """Er et familiemedlem i træet det samme som et på en slægtsside? 0 = nej, 1 = kun et almindeligt navn går igen, 2 = ja, det tyder det på."""
    faelles = {kanon(x) for x in (m.get("fornavn") or "").split()} & {kanon(x) for x in (d.get("fornavn") or "").split()}
    if navn_lighed(m.get("fornavn", ""), d.get("fornavn", "")) < (0.75 if faelles else 0.85):  # Nielsine og Hansine er to forskellige
        return 0
    foerste, anden = m["fornavn"].split()[0], d["fornavn"].split()[0]
    if kanon(foerste) != kanon(anden) and navn_lighed(foerste, anden) < 0.85 and len(faelles) < 2:
        # kun et mellemnavn går igen: det skal være skrevet ens og være sjældent (Rasmus Johannes er ikke Hans Aksel)
        ens = {norm_navn(x) for x in m["fornavn"].split()} & {norm_navn(x) for x in d["fornavn"].split()}
        if not {kanon(x) for x in ens} - _ALMINDELIGE - _OGSAA_HYPPIGE:
            return 0
    a, b = aar(m.get("foedt")), aar((d.get("foedt") or {}).get("dato"))
    if a and b and abs(a - b) > 3:
        return 0
    if rolle == "barn" and patronym(m.get("efternavn", "")) and patronym(d.get("efternavn", "")) and patronym(m["efternavn"]) != patronym(d["efternavn"]):
        return 1  # Ane Christensdatter er ikke Ane Rasmusdatter, selv om årstallet passer
    sjaeldent_efternavn = False
    if rolle != "barn" and m.get("efternavn") and d.get("efternavn"):
        deres = [d["efternavn"], *(d.get("andre") or [])]
        if max(navn_lighed(m["efternavn"], x) for x in deres) < 0.75:  # kvinder kan stå med både pige- og giftenavn, mænd kan ikke
            return 1 if d.get("koen") == "K" else 0
        sjaeldent_efternavn = any(navn_lighed(x, y) >= 0.85 for x in m["efternavn"].split() if patronym(x) not in _ALMINDELIGE for y in " ".join(deres).split())
    if (a and b and abs(a - b) <= 1) or sjaeldent_efternavn:
        return 2
    return 2 if faelles - _ALMINDELIGE - _OGSAA_HYPPIGE else 1


def varianter(besk: dict, maks: int = 4) -> list[tuple[str, str]]:
    """De (fornavn, efternavn)-par der er værd at søge på for en person. Det mest sandsynlige først."""
    fornavne = (besk.get("fornavn") or "").split()
    en = (besk.get("efternavn") or "").strip()
    if not fornavne:
        return [("", en)] if en else []
    f0 = fornavne[0]
    ud = [(f0, en)]
    lav = en.lower()
    if besk.get("koen") != "M":  # kvinder: -datter før ca. 1870, -sen efter, og mandens navn som gift
        if lav.endswith("sen") and patronym(en):
            ud.append((f0, en[:-2].rstrip("s") + "sdatter"))
        elif lav.endswith("datter"):
            ud.append((f0, en[:-6] + "en" if lav.endswith("sdatter") else en[:-6] + "sen"))
    far = (besk.get("far") or "").split()
    if far and patronym(en) != kanon(far[0]):
        f = far[0]
        if besk.get("koen") == "K":
            ud.append((f0, f + ("datter" if f.endswith("s") else "sdatter")))
        else:
            ud.append((f0, f + ("sen" if f[-2:] in ("us", "as", "is") else "en" if f.endswith("s") else "sen")))
    alt = _ALTERNATIVER.get(_enkel(f0), [])
    ud += [(x.capitalize(), en) for x in alt[:2]]
    if len(fornavne) > 1:
        ud.append((fornavne[1], en))
    for x in besk.get("andre") or []:
        ud.append((f0, x))
    set_, rene = set(), []
    for a, b in ud:
        n = (a.lower(), b.lower())
        if n not in set_ and (a or b):
            set_.add(n)
            rene.append((a, b))
    return rene[:maks]


STED_STOJ = {"", "sogn", "denmark", "danmark", "dk", "amt", "amts", "herred", "kommune", "region", "by", "i", "og", "ved", "county", "parish", "danish", "kirke"}


def sted_ord(*steder: str) -> set[str]:
    """De ord i et stednavn der siger noget (uden 'sogn', 'amt', 'Danmark' osv.)."""
    ud: set[str] = set()
    for s in steder:
        ud |= {x for x in re.split(r"[ ,/()]+", norm_navn(re.sub(r"[,/()]", " ", s or ""))) if len(x) > 2}
    return ud - {norm_navn(x) for x in STED_STOJ}


def _fuld(dato) -> str:
    """Datoen hvis den er kendt på dagen, ellers ''."""
    d = str(dato or "")
    return d if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d) else ""


def score_match(mine: dict, deres: dict) -> tuple[int, list[str]]:
    """Hvor sikker (0–100) er det, at to personbeskrivelser er samme person? Returnerer også begrundelser.

    mine/deres: {fornavn, efternavn, koen, foedt:{dato,sted}, doed:{dato,sted}, far, mor} (far/mor er navne).
    Valgfrit: andre (andre efternavne, fx som gift) og i mine også skoen (skønnet fødselsår ud fra familien).
    """
    grunde: list[str] = []
    fn = navn_lighed(mine.get("fornavn", ""), deres.get("fornavn", ""))
    en_a = [x for x in [mine.get("efternavn", ""), *(mine.get("andre") or [])] if x]
    en_b = [x for x in [deres.get("efternavn", ""), *(deres.get("andre") or [])] if x]
    en = max((navn_lighed(x, y) - (0.04 if i or j else 0) for i, x in enumerate(en_a) for j, y in enumerate(en_b)), default=0.6)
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
    beviser = int(mine.get("_beviser") or 0)  # noget ud over navnet der taler for (fx familien i samme husstand)

    def aar_point(felt: str, tekst: str, dagen: str, maks: float) -> float:
        nonlocal beviser
        da, db = (mine.get(felt) or {}).get("dato"), (deres.get(felt) or {}).get("dato")
        a, b = aar(da), aar(db)
        if a is None or b is None:
            return maks * 0.35
        diff = abs(a - b)
        if diff == 0:
            beviser += 1
            if _fuld(da) and _fuld(db):
                if _fuld(da) == _fuld(db):
                    grunde.append(f"{dagen} passer på dagen")
                    beviser += 2
                    return maks + 12
                return maks * 0.4  # samme år, men en anden dag
            grunde.append(f"{tekst} {a} passer")
            return maks
        if diff <= 2:
            grunde.append(f"{tekst} næsten ens ({a}/{b})")
            beviser += 1
            return maks * 0.75
        if diff <= 5:
            return maks * 0.3
        return -maks  # klart forskellige år
    point += aar_point("foedt", "fødselsår", "fødselsdagen", 25)
    point += aar_point("doed", "dødsår", "dødsdagen", 10)

    skoen, deres_aar = mine.get("skoen"), aar((deres.get("foedt") or {}).get("dato"))
    if skoen and deres_aar and aar((mine.get("foedt") or {}).get("dato")) is None:
        afvig = abs(skoen - deres_aar)
        if afvig > 35:
            return 0, ["levede på et andet tidspunkt"]
        if afvig <= 12:
            grunde.append("alderen passer med familien")
            point += 5

    ta, tb = sted_ord((mine.get("foedt") or {}).get("sted", "")), sted_ord((deres.get("foedt") or {}).get("sted", ""))
    if not ta or not tb:
        point += 3
    elif ta & tb:
        grunde.append("stedet passer")
        beviser += 1
        point += 10
    else:
        da, db = sted_ord((mine.get("doed") or {}).get("sted", "")), sted_ord((deres.get("doed") or {}).get("sted", ""))
        if (ta | da) & (tb | db):
            grunde.append("et sted går igen")
            beviser += 1
            point += 5
    for rolle, tekst in (("far", "faderens navn"), ("mor", "moderens navn")):
        a, b = mine.get(rolle), deres.get(rolle)
        if a and b:
            if navn_lighed(a, b) >= 0.75:
                point += 5
                beviser += 1
                grunde.append(f"{tekst} passer")
            else:
                point -= 8
    if not beviser:
        return max(0, min(50, round(point))), grunde + ["⚠ kun navnet passer"]
    if beviser < 2 and almindeligt_navn(mine.get("fornavn", ""), mine.get("efternavn", "")):
        point -= 12
        grunde.append("⚠ almindeligt navn – tjek godt efter")
    return max(0, min(100, round(point))), grunde


_AMTER = {norm_navn(x) for x in ("bornholm", "frederiksborg", "haderslev", "hjørring", "holbæk", "københavn", "maribo", "odense", "præstø", "randers", "ribe", "ringkøbing", "roskilde",
                                 "skanderborg", "sorø", "svendborg", "sønderborg", "thisted", "tønder", "vejle", "viborg", "åbenrå", "ålborg", "aalborg", "århus", "aarhus")}
_STED_ALMENE = {norm_navn(x) for x in ("mark", "gade", "vej", "mølle", "gård", "gårde", "hus", "huse", "store", "lille", "nørre", "sønder", "vester", "øster", "gammel", "ny", "nye", "kirkegård",
                                       "under", "over", "sankt", "skov", "strand", "hede", "norge", "norway", "sverige", "sweden", "tyskland", "germany", "usa", "states", "united",
                                       "folketælling", "kirkebog", "fødte", "døde", "viede", "konfirmerede", "mænd", "kvinder", "drenge", "piger", "opslag", "side", "foto", "fødselsdato",
                                       "vielsesdato", "sandsynligvis", "forældre", "faddere", "findgravsted", "gravsten", "dødsattest", "skifte")}


def sogne_ord(sted: str) -> set[str]:
    """Ordene for sogn, by og gård i et stednavn. Amt, herred og land tæller ikke med: at to er fra samme amt, siger ikke noget."""
    dele = [x.strip() for x in re.split(r"[,/()]", sted or "") if x.strip()]
    ud: set[str] = set()
    for i, d in enumerate(dele):
        if i and (norm_navn(d) in _AMTER or re.search(r"\b(amt|herred|county|region)\b", d, re.I)):
            continue
        ud |= {x for x in sted_ord(d) if not re.search(r"\d", x)}
    return ud - _STED_ALMENE


def _samme_navn(m: dict, d: dict) -> bool:
    """Kan de to være samme person efter navnet? Kvinder kan stå med mandens navn, så kun to forskellige -datter-navne tæller imod."""
    if navn_lighed(m.get("fornavn", ""), d.get("fornavn", "")) < 0.75:
        return False
    a, b = m.get("efternavn") or "", [x for x in [d.get("efternavn") or "", *(d.get("andre") or [])] if x]
    if not a or not b or max(navn_lighed(a, x) for x in b) >= 0.75:
        return True
    return d.get("koen") == "K" and not (a.lower().endswith("datter") and all(x.lower().endswith("datter") for x in b))


def _naesten_samme_dag(a: str, b: str) -> bool:
    """To datoer der kan være den samme, skrevet forkert af: 12. og 21. maj, 5. marts og 5. maj, eller samme dag året efter."""
    return (a[:4] == b[:4] and (a[5:7] == b[5:7] or a[8:] == b[8:])) or (a[5:] == b[5:] and abs(int(a[:4]) - int(b[:4])) <= 2)


def ikke_samme(mine: dict, deres: dict, familie: list[dict] | None = None, deres_familie: dict[str, list[dict]] | None = None, sikre: int = 0, point: int = 0) -> str:
    """Er et fund ikke værd at lægge til godkendelse? Returnerer grunden, eller '' hvis det skal med.

    Navn og årstal er ikke nok, for så mange hed det samme. Der må ikke være noget, der taler klart imod, og der skal være mindst én ting mere, der taler for:
    den præcise dag, et sted, familien eller et sjældent efternavn. mine kan have kendte (steder og kilder, familien vides at have været).
    familie er som Trae.familie, deres_familie er {partner, barn, foraelder}. sikre og point kommer fra sammenligningen af familierne."""
    for felt in ("foedt", "doed"):
        a, b = (_fuld((x.get(felt) or {}).get("dato")) for x in (mine, deres))
        if a and a == b:
            return ""
    if sikre >= 2:
        return ""
    for felt, tekst in (("foedt", "en anden fødselsdag"), ("doed", "en anden dødsdag")):
        a, b = (_fuld((x.get(felt) or {}).get("dato")) for x in (mine, deres))
        if a and b and not _naesten_samme_dag(a, b):
            return tekst
    if point < 0:
        return "en anden familie"
    fam, df = familie or [], deres_familie or {}
    ens = []
    for rolle, koen, tekst in (("faderen", "M", "en anden far"), ("moderen", "K", "en anden mor")):
        m, d = [x for x in fam if x["rolle"] == rolle], [x for x in df.get("foraelder", []) if x.get("koen") == koen]
        if m and d:
            if not _samme_navn(m[0], d[0]):
                return tekst
            ens.append(rolle)
    m, d = [x for x in fam if x["rolle"] in ("manden", "hustruen", "ægtefællen")], df.get("partner", [])
    if m and d and not any(_samme_navn(x, y) for x in m for y in d):
        return "en anden ægtefælle"
    if sikre or len(ens) == 2:
        return ""
    na, nb = ([kanon(x) for x in re.sub(r'"[^"]*"', " ", y.get("fornavn") or "").split()] for y in (mine, deres))
    ligner = lambda x, liste: any(x == z or navn_lighed(x, z) >= 0.85 for z in liste)  # noqa: E731
    if any(not ligner(x, nb) for x in na) and any(not ligner(x, na) for x in nb):
        return "andre fornavne"
    kendte = set().union(*(sogne_ord(x) for x in [(mine.get("foedt") or {}).get("sted", ""), (mine.get("doed") or {}).get("sted", ""), *(mine.get("kendte") or [])]))
    andre = sogne_ord((deres.get("foedt") or {}).get("sted", "")) | sogne_ord((deres.get("doed") or {}).get("sted", ""))
    if kendte & andre:
        return ""
    egne = [x for x in (mine.get("efternavn") or "").split() if not patronym(x) and len(x) > 2]
    if any(navn_lighed(x, y) >= 0.85 for x in egne for y in " ".join([deres.get("efternavn") or "", *(deres.get("andre") or [])]).split()):
        return ""
    return "kun navn og årstal passer"


def alder_passer_ikke(foraelder: dict, barn: dict, rolle: str = "") -> str:
    """'' hvis det kan være forælder og barn. Ellers en kort forklaring. foraelder/barn: {foedt:{dato}, doed:{dato}, koen}"""
    f, b, d = aar((foraelder.get("foedt") or {}).get("dato")), aar((barn.get("foedt") or {}).get("dato")), aar((foraelder.get("doed") or {}).get("dato"))
    kvinde = rolle == "mor" or foraelder.get("koen") == "K"
    navn = (foraelder.get("fornavn") or "forælderen").split()[0]
    if b is None:
        return ""
    if f is not None and b - f < 0:
        return f"{navn} er født efter barnet"
    if f is not None and b - f < 14:
        return f"{navn} var kun {b - f} år, da barnet blev født"
    if f is not None and b - f > (54 if kvinde else 85):
        return f"{navn} var {b - f} år, da barnet blev født"
    if d is not None and b > d + (0 if kvinde else 1):
        return f"{navn} døde, før barnet blev født"
    return ""


_KILDEN_TVIVLER = re.compile(r"\b(wrong|mistake|belongs?|doesn'?t|didn'?t|duplicate|not (?:the|his|her|their)|forkert|fejl)\b", re.I)


def kilden_tvivler(person: dict) -> str:
    """Nogle skriver en bemærkning i stedfeltet, fx »I was wrong about this child«. Returnerer den, hvis kilden selv er i tvivl."""
    for felt in ("foedt", "doed"):
        s = (person.get(felt) or {}).get("sted", "")
        if _KILDEN_TVIVLER.search(s):
            return s[:120]
    return ""


# ------------------------------------------------------------------ fri søgetekst


def tolk_soegning(tekst: str) -> dict:
    """'Jens Peter Hansen f. 1850 d. 1912 i Vildbjerg' → {fornavn, efternavn, foedt, doed, sted}."""
    t = " " + " ".join((tekst or "").replace(",", " , ").split()) + " "
    ud = {"fornavn": "", "efternavn": "", "foedt": "", "doed": "", "sted": ""}
    dato = r"(\d{1,2}[./-]\d{1,2}[./-]\d{4}|\d{4})"
    m = re.search(r"\b" + dato + r"\s*[-–]\s*" + dato + r"\b", t)
    if m:
        ud["foedt"], ud["doed"] = m[1], m[2]
        t = t.replace(m[0], " | ", 1)
    for felt, ord_ in (("foedt", r"(?:født|foedt|f\.|f|\*)"), ("doed", r"(?:død|doed|d\.|d|†)")):
        m = re.search(r"\s" + ord_ + r"\s*(?:den\s+|ca\.?\s+)?" + dato + r"(?=\s)", t, re.I)
        if m and not ud[felt]:
            ud[felt] = m[1]
            t = t.replace(m[0], " | ", 1)
    m = re.search(r"\s" + dato + r"(?=\s)", t)
    if m and not ud["foedt"]:
        ud["foedt"] = m[1]
        t = t.replace(m[0], " | ", 1)
    m = re.search(r"\s(?:i|fra|ved|,)\s+([A-Za-zÆØÅæøåÖöÄäÜü][^\d]*)$", t)
    if m:
        ud["sted"] = " ".join(m[1].replace(",", " ").split())
        t = t[:m.start()]
    rene = lambda x: [o for o in x.replace(",", " ").split() if re.search(r"[^\W\d]", o)]  # noqa: E731
    dele = [d for d in (rene(x) for x in t.split("|")) if d]
    ord_ = dele[0] if dele else []
    if len(dele) > 1 and not ud["sted"]:  # det der står efter årstallet er stedet: »Jens Hansen 1850 Vildbjerg«
        ud["sted"] = " ".join(dele[-1])
    if len(ord_) == 1:
        ud["fornavn" if _enkel(ord_[0]) in _KANON else "efternavn"] = ord_[0]
    elif ord_:
        ud["fornavn"], ud["efternavn"] = " ".join(ord_[:-1]), ord_[-1]
    ud["foedt"], ud["doed"] = norm_dato(ud["foedt"]), norm_dato(ud["doed"])
    return ud
