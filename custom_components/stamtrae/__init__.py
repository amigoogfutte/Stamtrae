"""Stamtræ: slægtsforskning i Home Assistant.

Personer og familier gemmes i /config/stamtrae/. Programmet udforsker slægtssider og arkiver i baggrunden (se kilder.py) og
lægger alt, hvad det finder, i en kø til godkendelse. Når der er nye forslag, sendes en notifikation til de valgte telefoner.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import secrets
import time
from datetime import timedelta
from pathlib import Path

from aiohttp import web

from homeassistant.components import frontend
from homeassistant.components.http import HomeAssistantView, StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_call_later, async_track_time_interval

from . import gedcom
from .const import APP_URL, DOMAIN, PANEL_URL_PATH, STORAGE_DIR, UDFORSK_HVER_TIME, USER_AGENT, VERSION
from .data import Trae, nyt_id
from .folketaelling import FilFejl, Folketaellinger, hent_disse, mangler_sted
from .hjaelp import norm_dato, tolk_soegning
from .kilder import KILDER, Udforsker, ft_forslag, soeg_alt, tjek_kilder
from .steder import Steder, noegle
from .tjenester import registrer

_LOGGER = logging.getLogger(__name__)
WWW = Path(__file__).parent / "www"
ID_RE = re.compile(r"^[0-9a-f]{10}$")
MOTOR = 2  # hæves når søgningen er blevet så meget bedre, at alle personer skal søges igen


class App:
    """Samler træet, udforskeren og gemning."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.trae = Trae(hass.config.path(STORAGE_DIR))
        self.ft = Folketaellinger(hass.config.path(STORAGE_DIR))
        self.ft_status: dict = {"koerer": False, "laest": 0, "fejl": "", "faerdig": None}
        self.ft_fil: dict = {}  # den fil der er lagt op og venter på at blive læst ind
        self.udf = Udforsker(self.trae, self.ft)
        self.laas = asyncio.Lock()
        self._venter_udforsk = None
        self.kildetjek: dict = {}
        self.steder = Steder(self.trae.mappe)

    @property
    def fotomappe(self) -> Path:
        return self.trae.mappe / "fotos"

    async def gem(self) -> None:
        await self.hass.async_add_executor_job(self.trae.gem)

    async def slaa_steder_op(self) -> None:
        """Find de steder, kortet ikke kender endnu. Kun stednavne sendes."""
        await self.steder.hent(async_get_clientsession(self.hass), self.trae, lambda: self.hass.async_add_executor_job(self.steder.gem))

    async def tjek(self) -> dict:
        """Spørg alle kilder om en kendt person og husk hvem der svarede."""
        k = await tjek_kilder(async_get_clientsession(self.hass))
        self.kildetjek = {"tid": int(time.time()), "kilder": k}
        return self.kildetjek

    async def ft_importer(self, kort: dict | None, aarstal: int | None) -> None:
        """Læs den oplagte folketælling ind i baggrunden, og søg så hele træet igennem i den."""
        fil, self.ft_fil = self.ft_fil, {}
        self.ft_status = {"koerer": True, "laest": 0, "fejl": "", "faerdig": None}

        def frem(n: int) -> None:
            self.ft_status["laest"] = n
        try:
            r = await self.hass.async_add_executor_job(self.ft.importer, fil["sti"], fil["navn"], kort, aarstal, frem)
            self.ft_status["faerdig"] = r
            for t in self.trae.tjek.values():
                t.pop("folketaelling", None)
            self.udforsk_snart(None, 1)
        except FilFejl as e:
            self.ft_status["fejl"] = str(e)
        except Exception as e:  # noqa: BLE001
            _LOGGER.exception("Stamtræ: kunne ikke læse folketællingen")
            self.ft_status["fejl"] = f"Filen kunne ikke læses ({type(e).__name__})"
        finally:
            self.ft_status["koerer"] = False
            await self.hass.async_add_executor_job(lambda: fil["sti"].unlink(missing_ok=True))

    async def udforsk(self, kun: str | None = None) -> None:
        if not self.trae.personer:
            return
        if self.udf.koerer:
            if kun:  # vent til den igangværende runde er færdig, så ønsket ikke går tabt
                self.udforsk_snart(kun, 20)
            return
        foer = {f["id"] for f in self.trae.afventer()}
        nye = await self.udf.koer(async_get_clientsession(self.hass), self.gem, kun)
        if nye:
            nye_fs = [f for f in self.trae.afventer() if f["id"] not in foer]
            await self.notificer(nye_fs)

    def udforsk_snart(self, kun: str | None = None, sek: float = 3) -> None:
        """Start en udforskning lidt senere (efter en godkendelse)."""
        if self._venter_udforsk:
            self._venter_udforsk()

        @callback
        def _koer(_now) -> None:
            self._venter_udforsk = None
            self.hass.async_create_background_task(self.udforsk(kun), "stamtrae_udforsk")
        self._venter_udforsk = async_call_later(self.hass, sek, _koer)

    async def notificer(self, nye: list[dict]) -> None:
        tjenester = self.trae.indst.get("notify") or []
        if not tjenester or not nye:
            return
        alle = len(self.trae.afventer())

        def navn(f: dict) -> str:
            p = f["person"] if f["person"].get("fornavn") or f["person"].get("efternavn") else self.trae.personer.get(f.get("til"), {})
            n = f"{p.get('fornavn', '')} {p.get('efternavn', '')}".strip()
            return {"gren": f"en hel gren til {n}", "omtale": f"en omtale af {n}", "ft": f"{n} i en folketælling"}.get(f.get("type"), n)
        navne = ", ".join(sorted({navn(f) for f in nye})[:4])
        besked = f"{len(nye)} nye fund – fx {navne}. {alle} venter i alt på godkendelse."
        for t in tjenester:
            try:
                if t == "persistent_notification":
                    await self.hass.services.async_call("persistent_notification", "create",
                                                        {"title": "🌳 Stamtræ", "message": besked + " [Åbn Stamtræ](/stamtrae-start#godkend)",
                                                         "notification_id": "stamtrae_forslag"})
                else:
                    await self.hass.services.async_call("notify", t, {"title": "🌳 Stamtræ", "message": besked,
                                                                      "data": {"url": "/stamtrae-start#godkend", "clickAction": "/stamtrae-start#godkend",
                                                                               "group": "stamtrae", "tag": "stamtrae"}})
            except Exception as e:  # noqa: BLE001 – en forkert tjeneste må ikke stoppe resten
                _LOGGER.warning("Stamtræ: kunne ikke sende notifikation via %s: %s", t, e)

    def notify_tjenester(self) -> list[dict]:
        ud = [{"id": "persistent_notification", "navn": "Notifikation i Home Assistant"}]
        for navn in sorted(self.hass.services.async_services().get("notify", {})):
            if navn in ("notify", "send_message", "persistent_notification"):
                continue
            ud.append({"id": navn, "navn": navn.replace("mobile_app_", "📱 ").replace("_", " ")})
        return ud

    # ---------------------------------------------------------------- fotos
    def _gem_foto(self, pid: str, data: bytes) -> str:
        from PIL import Image, ImageOps  # Home Assistant har Pillow
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((500, 500))
        self.fotomappe.mkdir(parents=True, exist_ok=True)
        navn = f"{pid}-{nyt_id()[:4]}.jpg"
        for gammel in self.fotomappe.glob(f"{pid}-*.jpg"):
            gammel.unlink(missing_ok=True)
        img.save(self.fotomappe / navn, "JPEG", quality=85)
        return navn

    async def hent_foto(self, pid: str, url: str) -> None:
        try:
            async with async_get_clientsession(self.hass).get(url, headers={"User-Agent": USER_AGENT}, timeout=30) as r:
                if r.status != 200:
                    return
                data = await r.read()
            navn = await self.hass.async_add_executor_job(self._gem_foto, pid, data)
            async with self.laas:
                if pid in self.trae.personer and not self.trae.personer[pid].get("foto"):
                    self.trae.personer[pid]["foto"] = navn
                    await self.gem()
        except Exception as e:  # noqa: BLE001
            _LOGGER.debug("Stamtræ: kunne ikke hente foto %s: %s", url, e)


# ==================================================================== HTTP


class _View(HomeAssistantView):
    requires_auth = True

    def __init__(self, app: App) -> None:
        self.app = app


async def _json(request: web.Request) -> dict:
    try:
        d = await request.json()
    except ValueError:
        return {}
    return d if isinstance(d, dict) else {}


def _bruger(request: web.Request) -> str:
    u = request.get("hass_user")
    return u.name if u else ""


class TraeView(_View):
    url = "/api/stamtrae/trae"
    name = "api:stamtrae:trae"

    async def get(self, request: web.Request) -> web.Response:
        t = self.app.trae
        if request.query.get("har") == str(t.ver) and not self.app.udf.koerer:
            return self.json({"uaendret": True, "udforsk": self.app.udf.status})
        d = t.til_app()
        d["udforsk"] = self.app.udf.status
        d["kildenavne"] = KILDER
        r = web.json_response(d, dumps=lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":")))
        r.enable_compression()
        return r


class PersonView(_View):
    url = "/api/stamtrae/person"
    name = "api:stamtrae:person"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        t = self.app.trae
        async with self.app.laas:
            pid = d.get("id")
            if pid:
                if not t.ret_person(pid, d.get("data") or {}):
                    return self.json_message("Personen findes ikke", 404)
            else:
                pid = t.ny_person(d.get("data") or {}, _bruger(request))
                rel = d.get("relation") or {}
                if rel.get("til") in t.personer and rel.get("rolle") in ("far", "mor", "foraelder", "partner", "barn"):
                    t.tilknyt(rel["til"], rel["rolle"], pid, rel.get("anden") if rel.get("anden") in t.personer else None)
                navn = f"{t.personer[pid].get('fornavn','')} {t.personer[pid].get('efternavn','')}"
                t.log_tilfoej(_bruger(request), f"Oprettede {navn.strip()}")
            await self.app.gem()
        return self.json({"id": pid, "ver": t.ver})


class AfkoblView(_View):
    """Det var ikke den samme person alligevel: vis (GET) eller fjern (POST) en kobling og de personer der kom med den."""

    url = "/api/stamtrae/afkobl"
    name = "api:stamtrae:afkobl"

    async def get(self, request: web.Request) -> web.Response:
        t, pid = self.app.trae, request.query.get("id", "")
        if pid not in t.personer:
            return self.json_message("Personen findes ikke", 404)
        return self.json({"kom_med": t.kommet_via(pid, request.query.get("kilde", ""))})

    async def post(self, request: web.Request) -> web.Response:
        d, t = await _json(request), self.app.trae
        pid, kilde = d.get("id"), str(d.get("kilde") or "")
        if pid not in t.personer or kilde.lower() not in (t.personer[pid].get("eksterne") or {}):
            return self.json_message("Personen er ikke koblet til den kilde", 404)
        async with self.app.laas:
            via = set(t.kommet_via(pid, kilde))
            slet = [x for x in d.get("slet") or [] if x in via]
            await self.app.hass.async_add_executor_job(t.kopi, "foer-afkobling")
            t.afkobl(pid, kilde, slet, _bruger(request))
            await self.app.gem()
        return self.json({"ok": True, "slettet": len(slet), "ver": t.ver})


class SletView(_View):
    url = "/api/stamtrae/slet"
    name = "api:stamtrae:slet"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        async with self.app.laas:
            p = self.app.trae.personer.get(d.get("id"), {})
            if not self.app.trae.slet_person(d.get("id", "")):
                return self.json_message("Personen findes ikke", 404)
            self.app.trae.log_tilfoej(_bruger(request), f"Slettede {p.get('fornavn','')} {p.get('efternavn','')}")
            await self.app.gem()
        return self.json({"ok": True, "ver": self.app.trae.ver})


class RelationView(_View):
    url = "/api/stamtrae/relation"
    name = "api:stamtrae:relation"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        t = self.app.trae
        a, b = d.get("a"), d.get("b")
        if a not in t.personer or b not in t.personer:
            return self.json_message("Personen findes ikke", 404)
        async with self.app.laas:
            if d.get("handling") == "fjern":
                t.fjern_relation(a, b)
            elif d.get("handling") == "gift":
                t.saet_gift(a, b, d.get("gift") or {})
            elif d.get("rolle") in ("far", "mor", "foraelder", "partner", "barn"):
                t.tilknyt(a, d["rolle"], b)
            await self.app.gem()
        return self.json({"ok": True, "ver": t.ver})


class GodkendView(_View):
    url = "/api/stamtrae/godkend"
    name = "api:stamtrae:godkend"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        t = self.app.trae
        ids = d.get("ids") or ([d["id"]] if d.get("id") else [])
        resultat = []
        hent: list[tuple[str, str]] = []
        async with self.app.laas:
            if not d.get("afvis") and any((t.forslag.get(x) or {}).get("type") == "gren" for x in ids):
                await self.app.hass.async_add_executor_job(t.kopi, "foer-gren")  # så hele grenen kan fortrydes
            for fid in ids:
                fs = t.forslag.get(fid)
                if d.get("afvis"):
                    resultat.append(t.afvis(fid, _bruger(request)))
                    continue
                pid = t.godkend(fid, _bruger(request), d.get("rettet") if len(ids) == 1 else None)
                resultat.append(pid)
                if pid and fs:
                    url = (fs.get("person") or {}).get("foto_url")
                    if url and not t.personer.get(pid, {}).get("foto"):
                        hent.append((pid, url))
            await self.app.gem()
        for pid, url in hent:
            self.app.hass.async_create_background_task(self.app.hent_foto(pid, url), "stamtrae_foto")
        if not d.get("afvis") and any(resultat) and t.indst.get("auto", True):
            self.app.udforsk_snart()
        return self.json({"ok": True, "resultat": resultat, "ver": t.ver})


class NytForslagView(_View):
    """Et fund fra en manuel søgning lægges i køen."""

    url = "/api/stamtrae/forslag"
    name = "api:stamtrae:forslag"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        t = self.app.trae
        if d.get("til") in t.personer and d.get("type") == "ft" and isinstance(d.get("fund"), dict) and isinstance(d["fund"].get("kilde"), dict):
            f = d["fund"]
            fs = ft_forslag(d["til"], {"person": f.get("person") or {}, "kilde": f["kilde"], "score": int(f.get("score") or 0), "grunde": ["valgt i en søgning af " + _bruger(request)],
                                       "husstand": [h for h in f.get("husstand") or [] if isinstance(h, dict)][:24], "aar": f.get("aar"), "sogn": str(f.get("sogn") or "")})
            async with self.app.laas:
                ny = t.tilfoej_forslag(fs)
                await self.app.gem()
            return self.json({"ok": True, "ny": ny, "ver": t.ver})
        if d.get("til") not in t.personer or d.get("type") not in ("match", "slaegtning", "omtale") or not isinstance(d.get("kilde"), dict):
            return self.json_message("Forkerte oplysninger", 400)
        async with self.app.laas:
            ny = t.tilfoej_forslag({"type": d["type"], "til": d["til"], "rolle": d.get("rolle", ""), "person": d.get("person") or {},
                                    "kilde": d["kilde"], "score": int(d.get("score") or 0), "uddrag": str(d.get("uddrag") or "")[:1000],
                                    "grunde": ["valgt i en søgning af " + _bruger(request)]})
            await self.app.gem()
        return self.json({"ok": True, "ny": ny, "ver": t.ver})


class UdforskView(_View):
    url = "/api/stamtrae/udforsk"
    name = "api:stamtrae:udforsk"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        kun = d.get("pid") if d.get("pid") in self.app.trae.personer else None
        if kun:
            self.app.trae.tjek.pop(kun, None)
        if self.app.udf.koerer:
            return self.json({"ok": False, "besked": "Udforskningen kører allerede"})
        self.app.hass.async_create_background_task(self.app.udforsk(kun), "stamtrae_udforsk")
        return self.json({"ok": True})


class SoegView(_View):
    """Søg i alle kilder på én gang. Tager enten fri tekst (»Jens Hansen f. 1850 i Vildbjerg«) eller udfyldte felter."""

    url = "/api/stamtrae/soeg"
    name = "api:stamtrae:soeg"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        t = self.app.trae
        f = {k: str(d.get(k, "") or "").strip()[:150] for k in ("fornavn", "efternavn", "foedt", "doed", "sted", "far", "mor")}
        if d.get("tekst"):
            f.update({k: v for k, v in tolk_soegning(str(d["tekst"])[:300]).items() if v})
        if not f["fornavn"] and not f["efternavn"]:
            return self.json_message("Skriv et navn", 400)
        besk = {"fornavn": f["fornavn"], "efternavn": f["efternavn"], "koen": d.get("koen") if d.get("koen") in ("M", "K") else "",
                "foedt": {"dato": norm_dato(f["foedt"]), "sted": f["sted"]}, "doed": {"dato": norm_dato(f["doed"]), "sted": ""}, "far": f["far"], "mor": f["mor"],
                "andre": [], "skoen": None, "erhverv": "", "steder": [f["sted"]] if f["sted"] else []}
        pid = d.get("pid")
        if pid in t.personer:  # brug alt hvad træet ved om personen
            mere = t.beskriv(pid)
            besk = {**mere, **{k: v for k, v in besk.items() if v and k not in ("foedt", "doed", "steder")},
                    "foedt": besk["foedt"] if besk["foedt"]["dato"] else mere["foedt"], "doed": besk["doed"] if besk["doed"]["dato"] else mere["doed"]}
        if d.get("kun_tolk"):
            return self.json({"tolket": f})
        til = [k for k in KILDER if (t.indst.get("kilder") or {}).get(k, True)]
        res = await soeg_alt(async_get_clientsession(self.app.hass), besk, til, self.app.ft, t.familie(pid) if pid in t.personer else None)
        for x in res["resultater"]:
            x["i_traeet"] = next((p for k in [x["kilde"], *x.get("ogsaa", [])] if (p := t.find_ekstern(k["navn"].lower(), k["id"]))), None)
        return self.json({**res, "tolket": f})


class KildetjekView(_View):
    url = "/api/stamtrae/kildetjek"
    name = "api:stamtrae:kildetjek"

    async def post(self, request: web.Request) -> web.Response:
        return self.json(await self.app.tjek())


class FolketaellingView(_View):
    """Folketællinger: GET viser dem der er lagt ind, POST læser den oplagte fil ind eller sletter en."""

    url = "/api/stamtrae/folketaelling"
    name = "api:stamtrae:folketaelling"

    async def get(self, request: web.Request) -> web.Response:
        a = self.app
        filer = await a.hass.async_add_executor_job(a.ft.filer)
        return self.json({"filer": filer, "mb": round(await a.hass.async_add_executor_job(a.ft.stoerrelse) / 1e6, 1), "status": a.ft_status,
                          "hent": hent_disse(a.trae, filer), "mangler_sted": mangler_sted(a.trae), "personer": a.ft.antal})

    async def post(self, request: web.Request) -> web.Response:
        d, a = await _json(request), self.app
        if a.ft_status["koerer"]:
            return self.json_message("Der bliver allerede læst en folketælling ind", 409)
        if d.get("slet"):
            await a.hass.async_add_executor_job(a.ft.slet, int(d["slet"]))
            return self.json({"ok": True})
        if not a.ft_fil or d.get("kode") != a.ft_fil.get("kode"):
            return self.json_message("Vælg filen igen", 400)
        kort = {str(k): int(v) for k, v in (d.get("kort") or {}).items() if isinstance(v, int) and v >= 0} or None
        aarstal = int(d["aar"]) if str(d.get("aar") or "").isdigit() else None
        a.ft_status["koerer"] = True
        a.hass.async_create_background_task(a.ft_importer(kort, aarstal), "stamtrae_folketaelling")
        return self.json({"ok": True})


class FolketaellingFilView(_View):
    """Læg en fil op. Den gemmes midlertidigt, og svaret viser, hvordan den bliver læst."""

    url = "/api/stamtrae/folketaelling/fil"
    name = "api:stamtrae:folketaelling_fil"

    async def post(self, request: web.Request) -> web.Response:
        a, hass = self.app, self.app.hass
        if a.ft_status["koerer"]:
            return self.json_message("Der bliver allerede læst en folketælling ind", 409)
        navn = re.sub(r"[^\w .()-]", "", request.query.get("navn", ""))[:120] or "folketælling.csv"
        sti = a.trae.mappe / "folketaelling-oplagt.tmp"
        f = await hass.async_add_executor_job(sti.open, "wb")
        ialt = 0
        try:
            async for bid in request.content.iter_chunked(1 << 20):
                ialt += len(bid)
                if ialt > 2_000_000_000:
                    return self.json_message("Filen er for stor", 413)
                await hass.async_add_executor_job(f.write, bid)
        finally:
            await hass.async_add_executor_job(f.close)
        try:
            v = await hass.async_add_executor_job(a.ft.forhaandsvis, sti, navn)
        except FilFejl as e:
            return self.json_message(str(e), 400)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Stamtræ: kunne ikke læse den oplagte fil")
            return self.json_message("Filen kunne ikke læses. Er det en csv-fil?", 400)
        a.ft_fil = {"sti": sti, "navn": navn, "kode": secrets.token_hex(6)}
        return self.json({**v, "navn": navn, "kode": a.ft_fil["kode"], "mb": round(ialt / 1e6, 1)})


class IndstillingerView(_View):
    url = "/api/stamtrae/indstillinger"
    name = "api:stamtrae:indstillinger"

    async def get(self, request: web.Request) -> web.Response:
        t = self.app.trae
        u = request["hass_user"]
        return self.json({"indst": t.indst, "tjenester": self.app.notify_tjenester(), "version": VERSION, "kildenavne": KILDER, "kildetjek": self.app.kildetjek,
                          "kopier": await self.app.hass.async_add_executor_job(t.kopier),
                          "mig": {"navn": u.name, "admin": bool(u.is_admin)}})

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        t = self.app.trae
        async with self.app.laas:
            if d.get("rod") in t.personer:
                t.indst["rod"] = d["rod"]
            for k in ("auto", "kun_doede"):
                if k in d:
                    t.indst[k] = bool(d[k])
            if isinstance(d.get("notify"), list):
                t.indst["notify"] = [str(x) for x in d["notify"]][:20]
            if isinstance(d.get("kilder"), dict):
                t.indst["kilder"] = {k: bool(v) for k, v in d["kilder"].items() if k in KILDER}
            if isinstance(d.get("ignorer"), str):  # et punkt i "Tjek træet", der er godt nok, som det er
                l = [x for x in t.indst.get("ignoreret", []) if x != d["ignorer"]]
                t.indst["ignoreret"] = (l if d.get("fjern") else [*l, d["ignorer"][:120]])[-500:]
            if "min_score" in d:
                t.indst["min_score"] = max(30, min(95, int(d["min_score"] or 60)))
            await self.app.hass.async_add_executor_job(t.gem_indst)
            await self.app.gem()
        if d.get("test_notify"):
            await self.app.notificer([{"person": {"fornavn": "Test", "efternavn": "Testesen"}}])
        return self.json({"ok": True, "indst": t.indst})


class ImportView(_View):
    url = "/api/stamtrae/import"
    name = "api:stamtrae:import"

    async def post(self, request: web.Request) -> web.Response:
        data = await request.read()
        if not data or len(data) > 50_000_000:
            return self.json_message("Filen er tom eller for stor", 400)
        personer, familier = await self.app.hass.async_add_executor_job(gedcom.laes, data)
        if not personer:
            return self.json_message("Fandt ingen personer i filen – er det en GEDCOM-fil (.ged)?", 400)
        t = self.app.trae
        async with self.app.laas:
            kopi = await self.app.hass.async_add_executor_job(t.kopi, "foer-import")
            if request.query.get("maade") == "erstat":
                t.personer, t.familier, t.forslag, t.tjek = {}, {}, {}, {}
                t.indst["rod"] = ""
            t.personer.update(personer)
            t.familier.update(familier)
            if not t.indst.get("rod") or t.indst["rod"] not in t.personer:
                t.indst["rod"] = next(iter(personer))
            t.log_tilfoej(_bruger(request), f"Importerede {len(personer)} personer fra GEDCOM")
            await self.app.hass.async_add_executor_job(t.gem_indst)
            await self.app.gem()
        return self.json({"ok": True, "personer": len(personer), "familier": len(familier), "kopi": kopi, "ver": t.ver})


class EksportView(_View):
    url = "/api/stamtrae/eksport"
    name = "api:stamtrae:eksport"

    async def get(self, request: web.Request) -> web.Response:
        t = self.app.trae
        tekst = await self.app.hass.async_add_executor_job(gedcom.skriv, t.personer, t.familier)
        return web.Response(body=tekst.encode("utf-8"), content_type="text/plain", charset="utf-8",
                            headers={"Content-Disposition": 'attachment; filename="stamtrae.ged"'})


class GendanView(_View):
    url = "/api/stamtrae/gendan"
    name = "api:stamtrae:gendan"

    async def post(self, request: web.Request) -> web.Response:
        d = await _json(request)
        async with self.app.laas:
            ok = await self.app.hass.async_add_executor_job(self.app.trae.gendan, str(d.get("navn", "")))
        return self.json({"ok": ok, "ver": self.app.trae.ver})


class FotoView(_View):
    url = "/api/stamtrae/foto/{pid}"
    name = "api:stamtrae:foto"

    async def get(self, request: web.Request, pid: str) -> web.StreamResponse:
        p = self.app.trae.personer.get(pid)
        if not p or not p.get("foto") or "/" in p["foto"]:
            return self.json_message("Intet foto", 404)
        f = self.app.fotomappe / p["foto"]
        if not f.exists():
            return self.json_message("Intet foto", 404)
        return web.FileResponse(f, headers={"Cache-Control": "private, max-age=31536000"})

    async def post(self, request: web.Request, pid: str) -> web.Response:
        if not ID_RE.match(pid) or pid not in self.app.trae.personer:
            return self.json_message("Personen findes ikke", 404)
        data = await request.read()
        if not data:
            async with self.app.laas:
                self.app.trae.personer[pid].pop("foto", None)
                await self.app.gem()
            return self.json({"ok": True})
        if len(data) > 25_000_000:
            return self.json_message("Billedet er for stort", 400)
        try:
            navn = await self.app.hass.async_add_executor_job(self.app._gem_foto, pid, data)
        except Exception:  # noqa: BLE001
            return self.json_message("Kunne ikke læse billedet", 400)
        async with self.app.laas:
            self.app.trae.personer[pid]["foto"] = navn
            await self.app.gem()
        return self.json({"ok": True, "foto": navn, "ver": self.app.trae.ver})


class StederView(_View):
    """Stederne i træet til kortet. GET viser dem, POST slår de manglende op eller flytter ét, der er sat forkert."""

    url = "/api/stamtrae/steder"
    name = "api:stamtrae:steder"

    def _svar(self) -> dict:
        s, t = self.app.steder, self.app.trae
        return {"steder": s.placer(t), "koerer": s.koerer, "mangler": len(s.mangler(t)), "fejl": s.fejl}

    async def get(self, request: web.Request) -> web.Response:
        return self.json(self._svar())

    async def post(self, request: web.Request) -> web.Response:
        d, s = await _json(request), self.app.steder
        if d.get("sted"):
            n = noegle(str(d["sted"]))
            if n not in s.i_traeet(self.app.trae):
                return self.json_message("Stedet findes ikke i træet", 404)
            if d.get("nulstil"):
                s.valgt.pop(n, None)
            else:
                try:
                    lat, lon = float(d["lat"]), float(d["lon"])
                except (KeyError, TypeError, ValueError):
                    return self.json_message("Mangler koordinater", 400)
                if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                    return self.json_message("Forkerte koordinater", 400)
                s.ret(n, lat, lon)
            await self.app.hass.async_add_executor_job(s.gem)
        elif s.mangler(self.app.trae) and not s.koerer:
            self.app.hass.async_create_background_task(self.app.slaa_steder_op(), "stamtrae_steder")
            await asyncio.sleep(0)
        return self.json(self._svar())


class AppRedirectView(HomeAssistantView):
    """Kort adresse: /stamtrae-start → appen."""

    url = "/stamtrae-start"
    name = "stamtrae:start"
    requires_auth = False

    async def get(self, request: web.Request) -> web.Response:
        raise web.HTTPFound(f"{APP_URL}/index.html")


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    data = hass.data.setdefault(DOMAIN, {})
    app: App | None = data.get("app")
    if app is None:
        app = App(hass)
        await hass.async_add_executor_job(app.trae.load)
        await hass.async_add_executor_job(app.ft.load)
        await hass.async_add_executor_job(app.steder.load)
        if app.trae.indst.get("motor") != MOTOR:  # søgningen er blevet bedre: prøv alle personer igen
            app.trae.tjek = {}
            app.trae.indst["motor"] = MOTOR
            await hass.async_add_executor_job(app.trae.gem_indst)
        data["app"] = app
        await hass.http.async_register_static_paths([StaticPathConfig(APP_URL, str(WWW), False)])
        for view in (TraeView(app), PersonView(app), SletView(app), AfkoblView(app), RelationView(app), GodkendView(app), NytForslagView(app),
                     UdforskView(app), SoegView(app), KildetjekView(app), FolketaellingView(app), FolketaellingFilView(app), IndstillingerView(app), ImportView(app), EksportView(app), GendanView(app),
                     FotoView(app), StederView(app), AppRedirectView()):
            hass.http.register_view(view)
        registrer(hass, app)

    frontend.async_register_built_in_panel(
        hass, component_name="iframe", sidebar_title="Stamtræ", sidebar_icon="mdi:family-tree",
        frontend_url_path=PANEL_URL_PATH, config={"url": f"{APP_URL}/index.html"}, require_admin=False, update=True)

    async def _runde(tjek: bool) -> None:
        if tjek:
            await app.tjek()
        if app.trae.indst.get("auto", True):
            await app.udforsk()

    @callback
    def _auto(_=None) -> None:
        hass.async_create_background_task(_runde(not app.kildetjek), "stamtrae_udforsk")

    @callback
    def _start(_=None) -> None:
        entry.async_on_unload(async_call_later(hass, 60, _auto))

    if hass.state is CoreState.running:
        _start()
    else:
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _start)
    entry.async_on_unload(async_track_time_interval(hass, _auto, timedelta(hours=UDFORSK_HVER_TIME)))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    frontend.async_remove_panel(hass, PANEL_URL_PATH)
    return True
