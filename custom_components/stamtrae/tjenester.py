"""Handlinger i Home Assistant, så personer kan slås op og lægges ind uden at åbne appen. Kun for administratorer.

- stamtrae.hent:    hele træet i kort form (navne, årstal, noter og bånd) og de forslag, der venter
- stamtrae.afkobl:  fjern en forkert kobling til en kilde, og de personer der kom med den
- stamtrae.slet:    slet personer, der ikke hører til i træet. Der gemmes en kopi af træet først
- stamtrae.afvis:   afvis forslag, der venter på godkendelse. Der gemmes en kopi af træet først
- stamtrae.steder:  hvor stederne i træet ligger (til kortet)
- stamtrae.tilfoej: nye personer, bånd og rettelser. Alt tjekkes først, og der gemmes en kopi af træet, så det kan fortrydes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import ServiceValidationError, Unauthorized

from .const import DOMAIN, VERSION
from .data import PERSON_FELTER, ROLLE_TEKST
from .hjaelp import norm_dato

if TYPE_CHECKING:
    from . import App

ROLLER = tuple(ROLLE_TEKST)
BAAND = vol.Schema({vol.Required("til"): str, vol.Required("rolle"): vol.In(ROLLER), vol.Optional("anden"): str})
TILFOEJ = vol.Schema({
    vol.Optional("personer", default=list): [vol.Schema({
        vol.Required("noegle"): str, vol.Required("data"): dict, vol.Optional("relation"): BAAND})],
    # person `hvem` bliver far/mor/partner/barn af `til`
    vol.Optional("relationer", default=list): [BAAND.extend({vol.Required("hvem"): str})],
    # kun de felter, der er med i data, bliver ændret
    vol.Optional("rettelser", default=list): [vol.Schema({vol.Required("id"): str, vol.Required("data"): vol.All(dict, vol.Length(min=1))})],
    # forkerte bånd mellem to personer (forælder/barn eller partnere) – løses, før de nye lægges ind
    vol.Optional("fjern", default=list): [vol.Schema({vol.Required("a"): str, vol.Required("b"): str})],
    vol.Optional("vielser", default=list): [vol.Schema({vol.Required("a"): str, vol.Required("b"): str, vol.Optional("dato", default=""): str, vol.Optional("sted", default=""): str})],
})

AFKOBL = vol.Schema({vol.Required("id"): str, vol.Required("kilde"): str, vol.Optional("slet", default=list): [str], vol.Optional("kun_vis", default=False): bool})
SLET = vol.Schema({vol.Required("ids"): vol.All([str], vol.Length(min=1))})
AFVIS = vol.Schema({vol.Required("ids"): vol.All([str], vol.Length(min=1))})


def registrer(hass: HomeAssistant, app: App) -> None:
    async def _bruger(call: ServiceCall) -> str:
        if not call.context.user_id:
            return "Home Assistant"
        u = await hass.auth.async_get_user(call.context.user_id)
        if u is None or not u.is_admin:
            raise Unauthorized(context=call.context)
        return u.name or ""

    async def _hent(call: ServiceCall) -> dict:
        await _bruger(call)
        t = app.trae
        ud = {}
        for pid, p in t.personer.items():
            far, mor = t.far_mor(pid)
            d = {k: p[k] for k in ("fornavn", "efternavn", "koen", "foedt", "doebt", "doed", "begravet", "lever", "erhverv", "noter", "kilder", "eksterne") if p.get(k) not in (None, "", {})}
            d.update({k: v for k, v in (("far", far), ("mor", mor), ("partnere", t.partnere(pid)), ("boern", t.boern(pid)),
                                        ("soeskende", t.soeskende(pid))) if v})
            ud[pid] = d
        venter = [{k: f[k] for k in ("id", "type", "til", "rolle", "person", "kilde", "score", "grunde", "familie") if f.get(k)} for f in t.afventer()]
        vielser = [{"a": f["partnere"][0], "b": f["partnere"][1], **f["gift"]} for f in t.familier.values() if f.get("gift") and len(f.get("partnere", [])) == 2]
        return {"version": VERSION, "rod": t.indst.get("rod", ""), "ver": t.ver, "personer": ud, "vielser": vielser, "forslag": venter}

    async def _tilfoej(call: ServiceCall) -> dict:
        af = await _bruger(call)
        t = app.trae
        nye, baand, rettelser = call.data["personer"], call.data["relationer"], call.data["rettelser"]
        fjern, vielser = call.data["fjern"], call.data["vielser"]
        if not any((nye, baand, rettelser, fjern, vielser)):
            raise ServiceValidationError("Der er ikke noget at tilføje")
        async with app.laas:
            # tjek alt, før noget ændres
            kendt = set(t.personer)
            for x in fjern:
                if x["b"] not in {*t.foraeldre(x["a"]), *t.boern(x["a"]), *t.partnere(x["a"])}:
                    raise ServiceValidationError(f"Der er ikke noget bånd mellem {x['a']} og {x['b']}")
            for x in rettelser:
                if x["id"] not in kendt:
                    raise ServiceValidationError(f"Kender ikke {x['id']}")
                if ukendt := set(x["data"]) - set(PERSON_FELTER) | set(x["data"]) & {"foto", "eksterne"}:
                    raise ServiceValidationError(f"Kan ikke rette {', '.join(sorted(ukendt))}")
            for x in nye:
                if x["noegle"] in kendt:
                    raise ServiceValidationError(f"Nøglen {x['noegle']} er brugt i forvejen")
                if not (str(x["data"].get("fornavn") or "").strip() or str(x["data"].get("efternavn") or "").strip()):
                    raise ServiceValidationError(f"{x['noegle']} mangler et navn")
                for r in (x.get("relation") or {}).get("til"), (x.get("relation") or {}).get("anden"):
                    if r and r not in kendt:
                        raise ServiceValidationError(f"Kender ikke {r}")
                kendt.add(x["noegle"])
            for b in baand:
                for r in (b["hvem"], b["til"], b.get("anden")):
                    if r and r not in kendt:
                        raise ServiceValidationError(f"Kender ikke {r}")

            for x in vielser:
                for r in (x["a"], x["b"]):
                    if r not in kendt:
                        raise ServiceValidationError(f"Kender ikke {r}")

            kopi = await hass.async_add_executor_job(t.kopi, "foer-tilfoej")
            ider: dict[str, str] = {}
            hvem = lambda i: f"{t.personer[i].get('fornavn', '')} {t.personer[i].get('efternavn', '')}".strip()  # noqa: E731
            for x in fjern:
                t.fjern_relation(x["a"], x["b"])
                t.log_tilfoej(af, f"Fjernede båndet mellem {hvem(x['a'])} og {hvem(x['b'])}")
            slaa = lambda r: ider.get(r, r) if r else None  # noqa: E731
            for x in nye:
                pid = ider[x["noegle"]] = t.ny_person(x["data"], af)
                if r := x.get("relation"):
                    t.tilknyt(slaa(r["til"]), r["rolle"], pid, slaa(r.get("anden")))
                p = t.personer[pid]
                t.log_tilfoej(af, f"Oprettede {p.get('fornavn', '')} {p.get('efternavn', '')}".strip())
            for b in baand:
                t.tilknyt(slaa(b["til"]), b["rolle"], slaa(b["hvem"]), slaa(b.get("anden")))
            for x in vielser:
                t.saet_gift(slaa(x["a"]), slaa(x["b"]), {"dato": norm_dato(x["dato"]), "sted": x["sted"].strip()[:200]})
            for x in rettelser:
                t.ret_person(x["id"], x["data"])
                p = t.personer[x["id"]]
                t.log_tilfoej(af, f"Rettede {p.get('fornavn', '')} {p.get('efternavn', '')}".strip())
            await app.gem()
        return {"ider": ider, "kopi": kopi, "ver": t.ver}

    async def _afkobl(call: ServiceCall) -> dict:
        af = await _bruger(call)
        t, pid, kilde = app.trae, call.data["id"], call.data["kilde"]
        if pid not in t.personer:
            raise ServiceValidationError(f"Kender ikke {pid}")
        async with app.laas:
            via = t.kommet_via(pid, kilde)
            navne = {x: f"{t.personer[x].get('fornavn', '')} {t.personer[x].get('efternavn', '')}".strip() for x in via}
            if call.data["kun_vis"]:
                return {"kom_med": navne, "eksterne": t.personer[pid].get("eksterne") or {}}
            if ukendt := set(call.data["slet"]) - set(via):
                raise ServiceValidationError(f"Kom ikke med koblingen: {', '.join(sorted(ukendt))}")
            kopi = await hass.async_add_executor_job(t.kopi, "foer-afkobling")
            t.afkobl(pid, kilde, call.data["slet"], af)
            await app.gem()
        return {"slettet": {x: navne[x] for x in call.data["slet"]}, "kopi": kopi, "ver": t.ver}

    async def _slet(call: ServiceCall) -> dict:
        af = await _bruger(call)
        t, ids = app.trae, list(dict.fromkeys(call.data["ids"]))
        async with app.laas:
            if ukendt := [x for x in ids if x not in t.personer]:
                raise ServiceValidationError(f"Kender ikke {', '.join(ukendt)}")
            navne = {x: f"{t.personer[x].get('fornavn', '')} {t.personer[x].get('efternavn', '')}".strip() for x in ids}
            kopi = await hass.async_add_executor_job(t.kopi, "foer-slet")
            for x in ids:
                t.slet_person(x)
                t.log_tilfoej(af, f"Slettede {navne[x]}")
            await app.gem()
        return {"slettet": navne, "personer": len(t.personer), "kopi": kopi, "ver": t.ver}

    async def _afvis(call: ServiceCall) -> dict:
        af = await _bruger(call)
        t, ids = app.trae, list(dict.fromkeys(call.data["ids"]))
        async with app.laas:
            venter = {f["id"] for f in t.afventer()}
            if ukendt := [x for x in ids if x not in venter]:
                raise ServiceValidationError(f"Venter ikke på godkendelse: {', '.join(ukendt)}")
            kopi = await hass.async_add_executor_job(t.kopi, "foer-afvis")
            antal = sum(t.afvis(x, af) for x in ids)
            await app.gem()
        return {"afvist": antal, "venter": len(t.afventer()), "kopi": kopi, "ver": t.ver}

    async def _steder(call: ServiceCall) -> dict:
        await _bruger(call)
        if call.data["slaa_op"] and not app.steder.koerer and app.steder.mangler(app.trae):
            hass.async_create_background_task(app.slaa_steder_op(), "stamtrae_steder")
        l = app.steder.placer(app.trae)
        return {"steder": [{k: x[k] for k in ("n", "lat", "lon", "rettet", "omtrent")} | {"antal": len(x["p"]), "kandidater": len(x["kand"])} for x in l],
                "koerer": app.steder.koerer, "mangler": len(app.steder.mangler(app.trae)), "fejl": app.steder.fejl}

    hass.services.async_register(DOMAIN, "steder", _steder, schema=vol.Schema({vol.Optional("slaa_op", default=False): bool}), supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "slet", _slet, schema=SLET, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "afvis", _afvis, schema=AFVIS, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "afkobl", _afkobl, schema=AFKOBL, supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(DOMAIN, "hent", _hent, schema=vol.Schema({}), supports_response=SupportsResponse.ONLY)
    hass.services.async_register(DOMAIN, "tilfoej", _tilfoej, schema=TILFOEJ, supports_response=SupportsResponse.OPTIONAL)
