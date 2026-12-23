"""Folketællinger som brugeren selv har hentet (fx fra Rigsarkivets »Folk i Fortiden«) og lagt ind.

Filerne læses ind i en lille database, /config/stamtrae/folketaelling.db, så der kan søges i dem uden net. Hele husstanden gemmes,
så hustru, børn og forældre kan bruges både som bevis for, at det er den rigtige person, og som nye forslag.
Ingen Home Assistant-afhængigheder, så logikken kan testes alene. Alle metoder er blokerende og skal køres i en tråd.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import sqlite3
import time
import zipfile
from collections.abc import Callable, Iterator
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path

from .hjaelp import aar, kanon, navn_lighed, norm_dato, norm_navn, patronym, score_match, sted_ord

AAR_HELE_LANDET = (1787, 1801, 1834, 1840, 1845, 1850, 1860, 1880, 1901)  # dem der er tastet helt ind
KILDE = "Folketælling"

# Kolonnenavne som de står i Folk i Fortiden, i Link-Lives' datasæt og i de gamle KIP-filer. Det første der findes, bruges.
FELTER: dict[str, tuple[str, ...]] = {
    "navn": ("navn", "fuldenavn", "personnavn", "name"),
    "fornavn": ("fornavn", "fornavne", "firstname"),
    "efternavn": ("efternavn", "lastname"),
    "alder": ("aldertal", "alderifyldteaar", "alder", "aldertekst", "age"),
    "foedt": ("foedselsdato", "foedeaar", "foedselsaar", "faarb", "birthyear"),
    "foedested": ("foedested", "foedestedcl", "birthplace"),
    "koen": ("koen", "sex", "gender"),
    "civil": ("civilstand", "civilstatus", "aegteskabeligstilling", "maritalstatus"),
    "stilling": ("stillingihusstand", "stillingihusstanden", "stillingihuset", "householdposition"),
    "erhverv": ("erhverv", "erhvervstilling", "occupation"),
    "sogn": ("sogn", "sognnavn", "transskriptionsenhed", "eventparish"),
    "herred": ("herred", "eventdistrict"),
    "amt": ("amt", "eventcounty"),
    "sted": ("stednavn", "adresse", "matrikeladresse", "matrnradresse", "gade"),
    "hus": ("husstandsnummer", "husstandsfamilienr", "husstandsnr", "husstnr", "husstandsnummerstand", "householdid", "familienr"),
    "enhed": ("transskriptionsnummer", "indtastningsnr", "indtastningsnrkipnr", "kipnr", "kildeid"),
    "nr": ("loebenummer", "loebenriindtastning", "loebenr", "lbnr", "paid"),
    "aar": ("folketaellingsaar", "taellingsaar", "kildeaar", "eventyear", "kilde", "aar"),
}
VIS_FELTER = (("navn", "Navn"), ("alder", "Alder"), ("foedt", "Fødselsdato eller -år"), ("foedested", "Fødested"), ("stilling", "Stilling i husstand"), ("erhverv", "Erhverv"),
              ("civil", "Civilstand"), ("koen", "Køn"), ("hus", "Husstandsnummer"), ("sted", "Stednavn"), ("sogn", "Sogn"), ("herred", "Herred"), ("amt", "Amt"))

KONE = re.compile(r"\b(kone|konen|hustru|hustrue|hustruen|madmoder|madmor|husmoder|huusmoder|husmor)\b")
BARN = re.compile(r"\b(b[øo]rn|barn|s[øo]n|datter|d[øo]tre|d[øo]ttre|s[øo]nner)\b")
IKKE_BARN = re.compile(r"pleje|foster|sted(b|s|d)|stif|stiv|barnebarn|b[øo]rneb[øo]rn|s[øo]nnes[øo]n|s[øo]nneb|datterb|datters|datterd|s[øo]nned|broder|s[øo]sters?\s?(b|s|d)|sviger|uægte|tjeneste")
KONES_TJENER = re.compile(r"svigermoder|enke")

SKEMA = """
CREATE TABLE IF NOT EXISTS filer(id INTEGER PRIMARY KEY, navn TEXT, aar INTEGER, antal INTEGER, tid INTEGER, omraade TEXT);
CREATE TABLE IF NOT EXISTS p(id INTEGER PRIMARY KEY, fil INTEGER, aar INTEGER, hus INTEGER, fk TEXT, ek TEXT, fa INTEGER, navn TEXT, alder TEXT, foedt TEXT, koen TEXT,
  civil TEXT, stilling TEXT, erhverv TEXT, foedested TEXT, sted TEXT, sogn INTEGER, noegle TEXT);
CREATE TABLE IF NOT EXISTS sogne(id INTEGER PRIMARY KEY, navn TEXT, herred TEXT, amt TEXT, UNIQUE(navn, herred, amt));
CREATE INDEX IF NOT EXISTS p_navn ON p(fk, ek, fa);
CREATE INDEX IF NOT EXISTS p_hus ON p(fil, hus);
"""


class FilFejl(ValueError):
    """Filen kan ikke bruges. Teksten vises til brugeren."""


def _kol(navn: str) -> str:
    """»Stilling i husstand« → stillingihusstand, »Køn (stand.)« → koen"""
    n = re.sub(r"\(\s*stand\.?\s*\)", "", navn.lower())
    for a, b in (("æ", "ae"), ("ø", "oe"), ("å", "aa"), ("ö", "oe"), ("ä", "ae")):
        n = n.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", n)


def gaet_kolonner(kolonner: list[str]) -> dict[str, int]:
    """Find selv ud af, hvilken kolonne der er hvad."""
    n = [_kol(k) for k in kolonner]
    n = [{"foedselsaar": "foedselsaar", "fodselsdato": "foedselsdato", "fodested": "foedested", "fodeaar": "foedeaar", "kon": "koen"}.get(x, x) for x in n]
    kort = {}
    for felt, navne in FELTER.items():
        for m in navne:
            if m in n:
                kort[felt] = n.index(m)
                break
    return kort


def _aabn(sti: Path, navn: str) -> Iterator[tuple[str, io.TextIOBase]]:
    """Giver hver tekstfil i filen (en csv, eller alle csv'er i en zip) med det rigtige tegnsæt."""
    def tekst(b: io.BufferedIOBase, proeve: bytes) -> io.TextIOBase:
        if proeve[:2] in (b"\xff\xfe", b"\xfe\xff"):
            kod = "utf-16"
        else:
            try:
                proeve[:proeve.rfind(b"\n") + 1 or None].decode("utf-8")
                kod = "utf-8-sig"
            except UnicodeDecodeError:
                kod = "cp1252"
        return io.TextIOWrapper(b, encoding=kod, errors="replace", newline="")

    if zipfile.is_zipfile(sti):
        with zipfile.ZipFile(sti) as z:
            navne = [i for i in z.infolist() if not i.is_dir() and i.filename.lower().endswith((".csv", ".txt", ".tsv")) and not i.filename.startswith("__MACOSX")]
            if any(i.filename.startswith("xl/") for i in z.infolist()):
                raise FilFejl("Det er et Excel-ark. Åbn det, og gem det som CSV, så kan det læses.")
            if not navne:
                raise FilFejl("Der er ingen csv-filer i zip-filen.")
            for i in navne:
                with z.open(i) as a:
                    proeve = a.read(200_000)
                with z.open(i) as b:
                    yield i.filename.rsplit("/", 1)[-1], tekst(b, proeve)
    else:
        with sti.open("rb") as b:
            proeve = b.read(200_000)
            b.seek(0)
            yield navn, tekst(b, proeve)


def _raekker(t: io.TextIOBase) -> tuple[list[str], Iterator[list[str]]]:
    csv.field_size_limit(10_000_000)
    foerste = t.readline()
    if not foerste.strip():
        raise FilFejl("Filen er tom.")
    if foerste.lstrip()[:1] in ("<", "{", "%"):
        raise FilFejl("Det ligner ikke en folketælling i csv-format.")
    skil = max(";,\t|", key=foerste.count)
    hoved = [x.strip() for x in next(csv.reader([foerste], delimiter=skil))]
    return hoved, csv.reader(t, delimiter=skil)


def _find_aar(tekst: str) -> int | None:
    m = re.search(r"(1[789]\d\d)", tekst or "")
    return int(m[1]) if m else None


def alder_tal(t: str) -> int | None:
    """»32«, »32 Aar«, »½«, »3/4«, »8 mdr.« → hele år"""
    t = (t or "").strip().lower()
    if not t:
        return None
    if re.search(r"\d+\s*/\s*\d+|[½¼¾]|m[aåd]|uge|dag|\bu\b", t) and not re.match(r"\d+\s*(aar|år)", t):
        m = re.match(r"(\d+)\s*[½¼¾]", t) or re.match(r"(\d+)\s+\d+\s*/", t)
        return int(m[1]) if m else 0
    m = re.match(r"(\d{1,3})(?:[.,]\d+)?", t)
    return int(m[1]) if m and int(m[1]) < 115 else None


@lru_cache(maxsize=60_000)
def _navnenoegler(navn: str) -> tuple[str, str]:
    dele = navn.replace(".", " ").split()
    if not dele:
        return "", ""
    return kanon(dele[0]), (patronym(dele[-1]) or norm_navn(dele[-1])) if len(dele) > 1 else ""


def _sted(t: str, sogn: str = "") -> str:
    """»Timring S.« → Timring Sogn, »her i Sognet« → det sogn folketællingen er fra"""
    t = (t or "").strip()
    lav = t.lower().rstrip(".")
    if not t:
        return ""
    if sogn and ("sognet" in lav or re.fullmatch(r"(her|ibid|ibidem|dito|do|sammesteds|her i (byen|sogn|sognet)|i (byen|sogn|sognet)|s\.? ?s)", lav)):
        return sogn if "sogn" in sogn.lower() else f"{sogn} Sogn"
    return re.sub(r"\s+[Ss]\.?$", " Sogn", t)


def _koen(t: str) -> str:
    t = (t or "").strip().lower()
    return "M" if t[:1] == "m" else "K" if t[:1] in ("k", "f") else ""


def rolle(r: dict, foerst: bool) -> str:
    """hoved / kone / barn / '' ud fra hvad der står om personen i husstanden."""
    t = f"{r.get('stilling') or ''} {r.get('erhverv') or ''}".lower()
    if foerst:
        return "hoved"
    if KONE.search(t) and not KONES_TJENER.search(t):
        return "kone"
    if BARN.search(t) and not IKKE_BARN.search(t):
        return "barn"
    return ""


class Folketaellinger:
    def __init__(self, mappe: str | Path) -> None:
        self.sti = Path(mappe) / "folketaelling.db"
        self.antal = 0
        self._navne: dict[str, list[str]] = {}  # efternavn -> stavemåder der findes i folketællingerne

    def _db(self) -> sqlite3.Connection:
        self.sti.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.sti, timeout=30)
        db.row_factory = sqlite3.Row
        db.executescript("PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;" + SKEMA)
        return db

    def load(self) -> None:
        self._navne = {}
        self.antal = 0
        if self.sti.exists():
            self.antal = sum(f["antal"] for f in self.filer())

    # ---------------------------------------------------------------- filer
    def filer(self) -> list[dict]:
        if not self.sti.exists():
            return []
        db = self._db()
        try:
            return [dict(r) for r in db.execute("SELECT * FROM filer ORDER BY aar, navn")]
        finally:
            db.close()

    def stoerrelse(self) -> int:
        return sum(f.stat().st_size for f in self.sti.parent.glob("folketaelling.db*")) if self.sti.exists() else 0

    def slet(self, fid: int) -> None:
        db = self._db()
        try:
            with db:
                db.execute("DELETE FROM p WHERE fil=?", (fid,))
                db.execute("DELETE FROM filer WHERE id=?", (fid,))
            db.execute("VACUUM")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            db.close()
        self.load()
        if not self.antal:
            for f in self.sti.parent.glob("folketaelling.db*"):
                f.unlink(missing_ok=True)

    def forhaandsvis(self, sti: Path, navn: str) -> dict:
        """Hvad er der i filen? Bruges til at vise brugeren, hvordan den bliver læst."""
        filer = 0
        svar: dict = {}
        for fnavn, t in _aabn(sti, navn):
            filer += 1
            if svar:
                continue
            hoved, rk = _raekker(t)
            kort = gaet_kolonner(hoved)
            eks = [r for _, r in zip(range(4), rk)]
            a = _find_aar(eks[0][kort["aar"]]) if eks and "aar" in kort and kort["aar"] < len(eks[0]) else None
            svar = {"kolonner": hoved, "kort": kort, "eksempler": eks, "aar": a or _find_aar(fnavn) or _find_aar(navn), "felter": VIS_FELTER}
        if not svar:
            raise FilFejl("Der er ikke noget i filen.")
        svar["filer"] = filer
        return svar

    def importer(self, sti: Path, navn: str, kort: dict[str, int] | None, aarstal: int | None, frem: Callable[[int], None] = lambda n: None) -> dict:
        """Læs hele filen ind. Samme fil og år lagt ind igen erstatter den gamle."""
        db = self._db()
        ialt, nye = 0, []
        try:
            with db:
                for fnavn, t in _aabn(sti, navn):
                    hoved, rk = _raekker(t)
                    k = kort if kort and max(kort.values(), default=0) < len(hoved) and not nye else gaet_kolonner(hoved)
                    if "navn" not in k and "fornavn" not in k:
                        if nye:
                            continue  # fx en indholdsfortegnelse i zip-filen
                        raise FilFejl("Jeg kan ikke finde en kolonne med navne. Kolonnerne er: " + ", ".join(hoved)[:300])
                    fid = db.execute("INSERT INTO filer(navn, aar, antal, tid, omraade) VALUES(?,?,0,?,'')", (fnavn, aarstal, int(time.time()))).lastrowid
                    antal, aarene, omr = self._laes(db, fid, k, rk, aarstal or _find_aar(fnavn), lambda n, f=ialt: frem(f + n))
                    if not antal:
                        db.execute("DELETE FROM filer WHERE id=?", (fid,))
                        continue
                    a = max(aarene, key=aarene.get)
                    for g in db.execute("SELECT id FROM filer WHERE navn=? AND aar=? AND id<>?", (fnavn, a, fid)).fetchall():
                        db.execute("DELETE FROM p WHERE fil=?", (g["id"],))
                        db.execute("DELETE FROM filer WHERE id=?", (g["id"],))
                    db.execute("UPDATE filer SET antal=?, aar=?, omraade=? WHERE id=?", (antal, a, omr, fid))
                    ialt += antal
                    nye.append(fid)
                if not ialt:
                    raise FilFejl("Der var ingen personer med navn og alder eller fødselsår i filen. Er året valgt rigtigt?")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            db.close()
        self.load()
        return {"personer": ialt, "filer": len(nye)}

    def _laes(self, db: sqlite3.Connection, fid: int, k: dict[str, int], rk: Iterator[list[str]], standard: int | None, frem) -> tuple[int, dict, str]:
        sogne: dict[tuple, int] = {}
        brugt: dict[str, int] = {}
        aarene: dict[int, int] = {}
        hus, sidste, antal, bunke = 0, None, 0, []

        def gem() -> None:
            db.executemany("INSERT INTO p(fil,aar,hus,fk,ek,fa,navn,alder,foedt,koen,civil,stilling,erhverv,foedested,sted,sogn,noegle) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", bunke)
            bunke.clear()
            time.sleep(0.004)  # lad Home Assistant komme til imens
        for nr, r in enumerate(rk):
            f = {x: " ".join(r[i].split()) if i < len(r) else "" for x, i in k.items()}
            navn = f.get("navn") or f"{f.get('fornavn', '')} {f.get('efternavn', '')}".strip()
            if not navn or not re.search(r"[^\W\d_]", navn):
                continue
            a = _find_aar(f.get("aar", "")) or standard
            if not a:
                continue
            al = alder_tal(f.get("alder", ""))
            fd = norm_dato(f.get("foedt", ""))
            fa = aar(fd) or (a - al if al is not None else None)
            if fa is None or not a - 115 <= fa <= a:
                fa, fd = (a - al, "") if al is not None else (None, "")
            s = (f.get("sogn", ""), f.get("herred", ""), f.get("amt", ""))
            if s not in sogne:
                db.execute("INSERT OR IGNORE INTO sogne(navn, herred, amt) VALUES(?,?,?)", s)
                sogne[s] = db.execute("SELECT id FROM sogne WHERE navn=? AND herred=? AND amt=?", s).fetchone()[0]
            brugt[s[0]] = brugt.get(s[0], 0) + 1
            hn = (s, f.get("enhed", ""), f.get("sted", ""), f.get("hus", "")) if f.get("hus") else None
            if hn is None or hn != sidste:  # uden husstandsnummer står hver person for sig selv
                hus += 1
            sidste = hn
            fk, ek = _navnenoegler(navn)
            nøgle = hashlib.sha1("|".join((str(a), s[0], f.get("enhed", ""), f.get("nr") or str(hus) + f.get("alder", ""), navn)).encode()).hexdigest()[:14]
            bunke.append((fid, a, hus, fk, ek, fa, navn[:120], f.get("alder", "")[:20], fd if len(fd) == 10 else "", _koen(f.get("koen", "")), f.get("civil", "")[:40],
                          f.get("stilling", "")[:120], f.get("erhverv", "")[:160], f.get("foedested", "")[:120], f.get("sted", "")[:120], sogne[s], nøgle))
            aarene[a] = aarene.get(a, 0) + 1
            antal += 1
            if len(bunke) >= 2000:
                gem()
                frem(antal)
        gem()
        stoerst = sorted((x for x in brugt if x), key=lambda x: -brugt[x])
        return antal, aarene, ", ".join(stoerst[:4]) + (f" og {len(stoerst) - 4} andre" if len(stoerst) > 4 else "")

    # ---------------------------------------------------------------- søgning
    def _husstand(self, db: sqlite3.Connection, r: sqlite3.Row) -> list[dict]:
        ud = []
        for i, x in enumerate(db.execute("SELECT * FROM p WHERE fil=? AND hus=? ORDER BY id LIMIT 40", (r["fil"], r["hus"]))):
            d = {k: x[k] for k in ("navn", "alder", "koen", "civil", "stilling", "erhverv", "foedested")}
            d.update({"foedt": x["foedt"] or (str(x["fa"]) if x["fa"] else ""), "rolle": rolle(d, i == 0), "mig": x["id"] == r["id"]})
            ud.append(d)
        if len(ud) == 1:
            ud[0]["rolle"] = ""
        return ud

    def _stavemaader(self, db: sqlite3.Connection, efternavn: str) -> list[str]:
        """Fløjborg → også Fløiborg, Flöyborg og Fløjbjerg. Kun for navne der ikke er -sen-navne, for dem er der styr på i forvejen."""
        o = efternavn.split()[-1]
        if pt := patronym(o):
            return [pt]
        n = norm_navn(o)
        if n not in self._navne:
            blød = lambda x: x.replace("j", "i").replace("v", "u")  # noqa: E731
            alle = [r[0] for r in db.execute("SELECT DISTINCT ek FROM p WHERE ek >= ? AND ek < ?", (n[:1], n[:1] + "\uffff"))] if len(n) > 3 else []
            self._navne[n] = [n] + [x for x in alle if x != n and abs(len(x) - len(n)) <= 2 and SequenceMatcher(None, blød(n), blød(x)).ratio() >= 0.86][:15]
        return self._navne[n]

    def _kun_efternavn(self, db: sqlite3.Connection, besk: dict, maks: int) -> list[dict]:
        """Alle husstande med et (sjældent) efternavn. Én linje pr. husstand."""
        eks = self._stavemaader(db, besk["efternavn"])
        sql = ("SELECT p.*, s.navn AS sognnavn, s.herred, s.amt FROM p JOIN sogne s ON s.id=p.sogn WHERE "
               f"ek IN ({','.join('?' * len(eks))})")
        arg: list = [*eks]
        if f := aar((besk.get("foedt") or {}).get("dato")):
            sql += " AND fa BETWEEN ? AND ?"
            arg += [f - 4, f + 4]
        steder, ud, set_ = sted_ord(*(besk.get("steder") or [])), [], set()
        for r in db.execute(sql + " ORDER BY id LIMIT 2000", arg).fetchall():
            if (r["fil"], r["hus"]) in set_ or (steder and not steder & sted_ord(r["sognnavn"], r["foedested"] or "", r["sted"] or "")):
                continue
            set_.add((r["fil"], r["hus"]))
            x = self._pak(r, self._husstand(db, r))
            ens = r["ek"] == eks[0]
            x.update({"score": 75 if ens else 60, "grunde": ["efternavnet passer" if ens else "efternavnet ligner"]})
            ud.append(x)
        return sorted(ud, key=lambda x: (-x["score"], x["aar"]))[:maks]

    def soeg(self, besk: dict, familie: list[dict] | None = None, maks: int = 8, pr_aar: int = 1, min_score: int = 0) -> list[dict]:
        """Find en person i de folketællinger der er lagt ind. familie = [{fornavn, efternavn, foedt, rolle}] fra træet."""
        if not self.antal:
            return []
        fornavne = (besk.get("fornavn") or "").split()
        efter = [x for x in [besk.get("efternavn", ""), *(besk.get("andre") or [])] if x]
        if besk.get("far") and patronym(efter[0] if efter else "") != kanon(besk["far"].split()[0]):
            efter.append(besk["far"].split()[0].rstrip("s") + "sen")
        if not fornavne and besk.get("efternavn"):
            db = self._db()
            try:
                return self._kun_efternavn(db, besk, 20)
            finally:
                db.close()
        if not fornavne or not efter:
            return []
        fks = list(dict.fromkeys(kanon(x) for x in fornavne[:2]))
        db = self._db()
        try:
            eks = list(dict.fromkeys(y for x in efter for y in self._stavemaader(db, x)))
        finally:
            db.close()
        f_aar, d_aar = aar((besk.get("foedt") or {}).get("dato")), aar((besk.get("doed") or {}).get("dato"))
        sql = f"SELECT p.*, s.navn AS sognnavn, s.herred, s.amt FROM p JOIN sogne s ON s.id=p.sogn WHERE fk IN ({','.join('?' * len(fks))}) AND ek IN ({','.join('?' * len(eks))})"
        arg: list = [*fks, *eks]
        midt, spand = (f_aar, 4) if f_aar else (besk.get("skoen"), 15)
        if midt:
            sql += " AND fa BETWEEN ? AND ?"
            arg += [midt - spand, midt + spand]
        if d_aar:
            sql += " AND aar <= ?"
            arg.append(d_aar + 1)
        db = self._db()
        try:
            fund = [x for r in db.execute(sql + " LIMIT 4000", arg).fetchall() if (x := self._vurder(db, besk, familie or [], r))]
        finally:
            db.close()
        fund.sort(key=lambda x: -x["score"])
        ud, pr, set_ = [], {}, set()
        for x in fund:
            if x["score"] < min_score or x["kilde"]["id"] in set_ or pr.get(x["aar"], 0) >= pr_aar:
                continue
            set_.add(x["kilde"]["id"])
            pr[x["aar"]] = pr.get(x["aar"], 0) + 1
            ud.append(x)
        return ud[:maks]

    def _pak(self, r: sqlite3.Row, hus: list[dict]) -> dict:
        """Et fund i den form, som appen og forslagene bruger."""
        dele = r["navn"].split()
        p = {"fornavn": " ".join(dele[:-1]) or r["navn"], "efternavn": dele[-1] if len(dele) > 1 else "", "koen": r["koen"],
             "foedt": {"dato": r["foedt"] or (f"ca. {r['fa']}" if r["fa"] else ""), "sted": _sted(r["foedested"], r["sognnavn"])}}
        if r["erhverv"] and not (KONE.search(r["erhverv"].lower()) or BARN.search(r["erhverv"].lower())):
            p["erhverv"] = r["erhverv"]
        omr = ", ".join(x for x in (r["sted"], f"{r['sognnavn']}{'' if 'sogn' in r['sognnavn'].lower() or not r['sognnavn'] else ' Sogn'}", r["herred"] and f"{r['herred'].replace(' Herred', '')} Herred") if x)
        return {"kilde": {"navn": KILDE, "id": f"{r['aar']}-{r['noegle']}", "url": "", "titel": f"Folketælling {r['aar']} · {omr}"}, "aar": r["aar"], "person": p,
                "husstand": hus[:24], "sogn": r["sognnavn"]}

    def _vurder(self, db: sqlite3.Connection, besk: dict, familie: list[dict], r: sqlite3.Row) -> dict | None:
        dele = r["navn"].split()
        p = {"fornavn": " ".join(dele[:-1]) or r["navn"], "efternavn": dele[-1] if len(dele) > 1 else "", "koen": r["koen"],
             "foedt": {"dato": r["foedt"] or (f"ca. {r['fa']}" if r["fa"] else ""), "sted": _sted(r["foedested"], r["sognnavn"])}}
        b = {**besk, "foedt": besk.get("foedt") or {}, "doed": besk.get("doed") or {}}
        groft, _ = score_match(b, p)
        if groft < 25:
            return None
        hus = self._husstand(db, r)
        kendte = []
        for f in familie:
            for h in hus:
                if h["mig"] or h.get("kendt"):
                    continue
                hd = h["navn"].split()
                fa_, ha = aar(f.get("foedt")), aar(h["foedt"])
                if fa_ and ha and abs(fa_ - ha) > 4:
                    continue
                en = navn_lighed(f.get("efternavn", ""), hd[-1]) if len(hd) > 1 and f.get("efternavn") else 0.6
                if navn_lighed(f.get("fornavn", ""), " ".join(hd[:-1]) or h["navn"]) >= 0.75 and (en >= 0.85 or (fa_ and ha)):
                    h["kendt"] = f["rolle"]
                    kendte.append(f"{f['rolle']} {hd[0]} bor der også")
                    break
        b["_beviser"] = len(kendte)
        score, grunde = score_match(b, p)
        score += min(30, 14 * len(kendte))
        grunde = [*kendte[:4], *grunde]
        steder = sted_ord(*(besk.get("steder") or []), b["foedt"].get("sted", ""))
        if steder & sted_ord(r["sognnavn"]) and "stedet passer" not in grunde:
            score += 8
            grunde.append("sognet passer")
        if d := (besk.get("erhverv") or "").lower():
            if len(d) > 3 and d.split(",")[0] in (r["erhverv"] or "").lower():
                score += 5
                grunde.append("erhvervet passer")
        return {**self._pak(r, hus), "score": max(0, min(97, score)), "grunde": grunde}


def slaegt_i_husstanden(hus: list[dict]) -> list[tuple[str, dict, str]]:
    """Hvem i husstanden er personens nære familie? Returnerer [(rolle, person, begrundelse)]."""
    mig = next((h for h in hus if h.get("mig")), None)
    if not mig or len(hus) < 2 or not mig.get("rolle"):
        return []
    hoved = next((h for h in hus if h["rolle"] == "hoved"), None)
    kone = next((h for h in hus if h["rolle"] == "kone"), None)
    boern = [h for h in hus if h["rolle"] == "barn"]
    ud = []
    if mig["rolle"] in ("hoved", "kone"):
        anden = kone if mig["rolle"] == "hoved" else hoved
        if anden:
            ud.append(("partner", anden, "bor sammen som mand og kone"))
        ud += [("barn", b, "står som barn i husstanden") for b in boern]
    elif mig["rolle"] == "barn" and hoved:
        if hoved["koen"] == "K" or (not hoved["koen"] and "enke" in f"{hoved['stilling']} {hoved['erhverv']} {hoved['civil']}".lower().split()):
            ud.append(("mor", hoved, "står som husstandens overhoved"))
        else:
            ud.append(("far", hoved, "står som husstandens overhoved"))
            if kone:
                ud.append(("mor", kone, "⚠ kan også være en stedmor"))
    return ud


def til_person(h: dict, rolle_: str, sogn: str = "") -> dict:
    dele = h["navn"].split()
    koen = h["koen"] or {"far": "M", "mor": "K"}.get(rolle_, "")
    erh = h["erhverv"] or ""
    d = {"fornavn": " ".join(dele[:-1]) or h["navn"], "efternavn": dele[-1] if len(dele) > 1 else "", "koen": koen, "lever": False,
         "foedt": {"dato": h["foedt"] if len(h["foedt"]) == 10 else f"ca. {h['foedt']}" if h["foedt"] else "", "sted": _sted(h["foedested"], sogn)}}
    if erh and not (KONE.search(erh.lower()) or BARN.search(erh.lower())):
        d["erhverv"] = erh
    return d


def hent_disse(trae, filer: list[dict]) -> list[dict]:
    """Hvilke sogne og år er værd at hente for det træ man har? Mest nyttige først."""
    ud: dict[str, dict] = {}
    har = {(f["aar"], o) for f in filer for o in sted_ord((f["omraade"] or "").replace(",", " "))}
    for pid, p in trae.personer.items():
        if trae.lever(pid):
            continue
        b = trae.beskriv(pid)
        f = aar(b["foedt"].get("dato")) or b["skoen"]
        if not f:
            continue
        d = aar(b["doed"].get("dato")) or f + 70
        aarene = [a for a in AAR_HELE_LANDET if f <= a <= d]
        for s in b["steder"]:
            sogn = re.sub(r"\b(sogn|by|kirke)\b\.?", "", re.split(r"[,(]", s)[0], flags=re.I).strip()
            o = sted_ord(sogn)
            if not o or not aarene:
                continue
            mangler = [a for a in aarene if not any((a, x) in har for x in o)]
            if not mangler:
                continue
            u = ud.setdefault(norm_navn(sogn), {"sogn": sogn, "aar": {}, "navne": []})
            for a in mangler:
                u["aar"][a] = u["aar"].get(a, 0) + 1
            navn = f"{p.get('fornavn', '')} {p.get('efternavn', '')}".strip()
            if navn and navn not in u["navne"]:
                u["navne"].append(navn)
    ud_ = sorted(ud.values(), key=lambda u: -sum(u["aar"].values()))[:8]
    return [{"sogn": u["sogn"], "aar": sorted(u["aar"]), "navne": u["navne"][:4], "flere": max(0, len(u["navne"]) - 4)} for u in ud_]


def mangler_sted(trae) -> list[str]:
    """Afdøde der levede i folketællingernes tid, men hvor der ikke står noget sted – så programmet ved ikke, hvilket sogn der skal hentes."""
    ud = []
    for pid, p in trae.personer.items():
        if trae.lever(pid):
            continue
        b = trae.beskriv(pid)
        f = aar(b["foedt"].get("dato")) or b["skoen"]
        if f and f <= AAR_HELE_LANDET[-1] and not b["steder"]:
            ud.append((f, f"{p.get('fornavn', '')} {p.get('efternavn', '')}".strip() + f" ({'' if aar(b['foedt'].get('dato')) else 'ca. '}{f})"))
    return [x for _, x in sorted(ud)][:8]
