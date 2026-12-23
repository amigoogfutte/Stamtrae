"""Midlertidig test af Link-Lives. Kan kun hente (GET) fra link-lives.dk, kun for administratorer, og slår sig selv fra efter 6 timer. Fjernes igen."""

from __future__ import annotations

import asyncio
import re
import time
from urllib.parse import urlsplit

import aiohttp

from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN, USER_AGENT

VAERT = "link-lives.dk"
UDLOEB = 6 * 3600


def _ok(url: str) -> bool:
    d = urlsplit(url)
    h = (d.hostname or "").lower()
    return d.scheme == "https" and d.port in (None, 443) and not d.username and (h == VAERT or h.endswith("." + VAERT))


def registrer(hass: HomeAssistant) -> None:
    start = time.monotonic()

    async def _hent(call: ServiceCall) -> dict:
        if call.context.user_id:
            u = await hass.auth.async_get_user(call.context.user_id)
            if u is None or not u.is_admin:
                raise Unauthorized(context=call.context)
        if time.monotonic() - start > UDLOEB:
            raise HomeAssistantError("Testen er udløbet")
        svar = []
        for k in (call.data.get("kald") or [])[:8]:
            url = str(k.get("url", ""))
            if not _ok(url):
                raise HomeAssistantError(f"Kun {VAERT} er tilladt")
            t0 = time.monotonic()
            try:
                async with async_get_clientsession(hass).get(url, params=k.get("params"), allow_redirects=False,
                                                             headers={"User-Agent": USER_AGENT, "Accept": str(k.get("accept", "*/*"))},
                                                             timeout=aiohttp.ClientTimeout(total=30)) as r:
                    tekst = (await r.content.read(6_000_000)).decode("utf-8", "replace")
                    d = {"url": str(r.url), "status": r.status, "type": r.headers.get("Content-Type", ""), "videre": r.headers.get("Location", ""), "laengde": len(tekst)}
                    if k.get("find"):
                        om = min(int(k.get("om", 120)), 1500)
                        d["fund"] = [tekst[max(0, m.start() - om):m.end() + om] for m in list(re.finditer(str(k["find"]), tekst))[:min(int(k.get("maks", 20)), 60)]]
                    else:
                        s = int(k.get("start", 0))
                        d["tekst"] = tekst[s:s + min(int(k.get("n", 2000)), 25000)]
            except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
                d = {"url": url, "fejl": f"{type(e).__name__}: {e}"}
            d["sek"] = round(time.monotonic() - t0, 2)
            svar.append(d)
            await asyncio.sleep(1)
        return {"svar": svar}

    hass.services.async_register(DOMAIN, "linktest", _hent, supports_response=SupportsResponse.ONLY)
