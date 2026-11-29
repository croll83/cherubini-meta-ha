"""Client per l'API locale del gateway Cherubini METAHome."""
from __future__ import annotations
import asyncio
import logging
import math
import aiohttp

_LOGGER = logging.getLogger(__name__)

# mappa azione -> (nome comando, frame 433 grezzo)
CMD = {
    "up":   ("fullOn",            "05,07,01"),
    "down": ("fullOff",           "01,07,01"),
    "stop": ("stop",              "0A,0A,01"),
    "my":   ("preferredPosition", "0A,1E,01"),
}

# Z-Wave: l'app (com.cherubini.meta 1.14.0, template "switchBinarySet") manda
# i comandi Z-Ware via /api/zCmd/ZWCmd con uriAPI = CGI zwif_switch;
# cmd 4 = set, value 255 = acceso / 0 = spento, dur = durata (255 = default
# del dispositivo, quella che l'app usa se l'utente non ne ha impostata una).
ZW_CMD_PATH = "/api/zCmd/ZWCmd"
ZWIF_SWITCH = "/cgi/zcgi/networks//zwif_switch"
ZW_SWITCH_SET = 4
ZW_ON = 255
ZW_OFF = 0
ZW_DUR_DEFAULT = 255

# "connection: close": il gateway chiude i keep-alive idle e il primo riuso
# della connessione stantia esplode con ECONNRESET — meglio una connessione
# fresca per ogni comando (LAN, latenza irrilevante, comandi rari).
_HEADERS = {"appid": "metaCherubini", "content-type": "application/json",
            "connection": "close"}


from homeassistant.exceptions import HomeAssistantError


class CherubiniApiError(HomeAssistantError):
    """Errore generico API.

    Deriva da HomeAssistantError così `continue_on_error` nelle automazioni
    può sopprimerlo: un'eccezione "sconosciuta" abortirebbe la sequenza
    (è quello che lasciava le luci accese nel Buonanotte).
    """


class CherubiniAuthError(CherubiniApiError):
    """Credenziali errate / sessione non valida."""


class CherubiniMetaApi:
    """Parla con il gateway METAHome via la sua API HTTP locale."""

    def __init__(self, session: aiohttp.ClientSession, host: str,
                 username: str, password: str) -> None:
        self._session = session
        self._host = host
        self._user = username
        self._pass = password
        self._token: str | None = None
        self._lock = asyncio.Lock()
        # dispositivi non gestiti già segnalati nel log (una volta sola)
        self._logged_unsupported: set[str] = set()

    @property
    def _base(self) -> str:
        return f"http://{self._host}"

    async def _post(self, path: str, body: dict, auth: bool = True,
                    _retry: bool = True):
        headers = dict(_HEADERS)
        if auth:
            headers["authorization"] = self._token or ""
        try:
            async with self._session.post(
                self._base + path, json=body, headers=headers,
                timeout=aiohttp.ClientTimeout(total=15),
            ) as resp:
                return resp.status, await resp.text()
        except (aiohttp.ServerDisconnectedError, aiohttp.ClientOSError) as err:
            # connessione resettata dal gateway: un retry su connessione
            # fresca risolve quasi sempre
            if _retry:
                _LOGGER.debug("connessione resettata (%s), retry", err)
                await asyncio.sleep(0.3)
                return await self._post(path, body, auth=auth, _retry=False)
            raise CherubiniApiError(f"connessione fallita: {err}") from err
        except aiohttp.ClientError as err:
            raise CherubiniApiError(f"connessione fallita: {err}") from err
        except asyncio.TimeoutError as err:
            raise CherubiniApiError("timeout") from err

    async def login(self) -> dict:
        import json
        status, text = await self._post(
            "/api/zCmd/login",
            {"uriAPI": "/register/login",
             "uriData": {"usrname": self._user, "passwd": self._pass, "email": ""}},
            auth=False,
        )
        if status != 200:
            raise CherubiniAuthError(f"login HTTP {status}")
        try:
            data = json.loads(text)
        except ValueError as err:
            raise CherubiniApiError("risposta login non valida") from err
        token = data.get("widToken")
        if not token:
            raise CherubiniAuthError("credenziali errate")
        self._token = token
        return data

    async def _auth_post(self, path: str, body: dict):
        if not self._token:
            await self.login()
        status, text = await self._post(path, body)
        if status in (401, 403):
            await self.login()
            status, text = await self._post(path, body)
        return status, text

    async def get_dashboard(self) -> list:
        import json
        async with self._lock:
            status, text = await self._auth_post(
                "/api/lCmd/getFullDashboard",
                {"uriAPI": "/dashboard/getFullDashboard", "uriData": {}})
        if status != 200:
            raise CherubiniApiError(f"dashboard HTTP {status}")
        try:
            return json.loads(text)
        except ValueError as err:
            raise CherubiniApiError("dashboard non valida") from err

    async def control(self, ifd: str, action: str) -> None:
        uri_api, frame = CMD[action]
        body = {"uriAPI": uri_api,
                "uriData": {"ifd": ifd,
                            "cmdBytes": [{"data": frame + "\r", "delay": 0}]}}
        async with self._lock:
            status, _ = await self._auth_post("/api/ch433Cmd/control", body)
        if status != 200:
            raise CherubiniApiError(f"control HTTP {status}")

    async def switch_binary_set(self, ifd: int, on: bool,
                                dur: int | None = None) -> None:
        """Accende/spegne un'interfaccia Z-Wave COMMAND_CLASS_SWITCH_BINARY.

        Stesso body dell'app (switchBinaryClass.set): uriData con cmd/ifd/
        value/dur, più preParam/timeStamp/firstDelay del template, che
        l'app passa così com'è all'HTTP POST.
        """
        body = {
            "uriAPI": ZWIF_SWITCH,
            "uriData": {
                "cmd": ZW_SWITCH_SET,
                "ifd": ifd,
                "value": ZW_ON if on else ZW_OFF,
                "dur": dur or ZW_DUR_DEFAULT,
            },
            "preParam": ["ifd"],
            "timeStamp": 0,
            "firstDelay": 1000,
        }
        async with self._lock:
            status, text = await self._auth_post(ZW_CMD_PATH, body)
        _LOGGER.debug("zwif_switch ifd=%s on=%s -> HTTP %s %s",
                      ifd, on, status, (text or "")[:200])
        if status != 200:
            raise CherubiniApiError(f"zwif_switch HTTP {status}")

    async def get_devices(self) -> list[dict]:
        """Scopre dal dashboard tapparelle 433 e relè Z-Wave on/off.

        Ogni elemento ha "kind" ("cover" o "switch") e "ifd" (if_desc,
        l'identificativo da usare nei comandi).
        """
        from .const import IF_SWITCH_BINARY, IF_TAPPARELLA
        devices = []
        for nd in await self.get_dashboard():
            if not isinstance(nd, dict):
                continue
            itf = nd.get("interface", {}) or {}
            if not isinstance(itf, dict):
                itf = {}
            name = itf.get("name")
            if name == IF_TAPPARELLA:
                devices.append(self._parse_cover(nd, itf))
            elif name == IF_SWITCH_BINARY and nd.get("deviceType") != "WIFI":
                # i relè WiFi usano un altro percorso nell'app (wifiSimpleSwitch)
                devices.append(self._parse_switch(nd, itf))
            else:
                self._log_unsupported(nd)
        return devices

    async def get_covers(self) -> list[dict]:
        """Solo le tapparelle (compatibilità)."""
        return [d for d in await self.get_devices() if d["kind"] == "cover"]

    @staticmethod
    def _additional(nd: dict) -> dict:
        ad = nd.get("additional", {}) or {}
        return ad if isinstance(ad, dict) else {}

    def _parse_cover(self, nd: dict, itf: dict) -> dict:
        ad = self._additional(nd)
        st = (itf.get("statusData") or {}).get("state")
        pos = int(st) if isinstance(st, (int, float)) and 0 <= st <= 100 else None
        return {
            "kind": "cover",
            "ifd": itf.get("if_desc"),
            "n_id": nd.get("n_id"),
            "name": ad.get("epName") or ad.get("roomName") or str(nd.get("n_id")),
            "room": ad.get("roomName"),
            "position": pos,
        }

    def _parse_switch(self, nd: dict, itf: dict) -> dict:
        ad = self._additional(nd)
        sd = itf.get("statusData") or {}
        st = sd.get("state") if isinstance(sd, dict) else None
        is_on = None
        if isinstance(st, (int, float)) and not isinstance(st, bool):
            is_on = st > 0
        # l'app usa headerData.duration (= additional.duration) se impostata
        dur = ad.get("duration")
        if isinstance(dur, str):
            # l'app fa `duration * 1`: una stringa numerica vale come numero
            try:
                dur = float(dur)
            except ValueError:
                dur = None
        if not (isinstance(dur, (int, float)) and not isinstance(dur, bool)
                and math.isfinite(dur) and dur > 0):
            dur = None
        return {
            "kind": "switch",
            "ifd": itf.get("if_desc"),
            "n_id": nd.get("n_id"),
            "name": ad.get("epName") or ad.get("roomName") or str(nd.get("n_id")),
            "room": ad.get("roomName"),
            "is_on": is_on,
            "duration": int(dur) if dur is not None else None,
        }

    def _log_unsupported(self, nd: dict) -> None:
        """Logga in debug, una volta, i dispositivi del gateway non gestiti.

        Serve per aggiungere nuovi tipi (es. dimmer Z-Wave): con il logger
        `custom_components.cherubini_meta` a debug l'utente può mandarci
        interfaccia e descrizione del dispositivo.
        """
        itf = nd.get("interface", {}) or {}
        if not isinstance(itf, dict):
            return
        key = f"{nd.get('n_id')}|{itf.get('name')}|{itf.get('if_desc')}"
        if key in self._logged_unsupported:
            return
        self._logged_unsupported.add(key)
        ad = nd.get("additional", {}) or {}
        if not isinstance(ad, dict):
            ad = {}
        _LOGGER.debug(
            "Dispositivo non gestito: n_id=%s interface=%s if_desc=%s deviceType=%s "
            "nodeName=%s epName=%s roomName=%s statusData=%s",
            nd.get("n_id"), itf.get("name"), itf.get("if_desc"), nd.get("deviceType"),
            nd.get("nodeName"), ad.get("epName"), ad.get("roomName"),
            str(itf.get("statusData"))[:200],
        )
