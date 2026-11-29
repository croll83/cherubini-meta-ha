"""Coordinator: polling periodico del dashboard del gateway."""
from __future__ import annotations
from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CherubiniMetaApi, CherubiniApiError
from .const import DOMAIN, DEFAULT_SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)


class CherubiniCoordinator(DataUpdateCoordinator):
    """Tiene aggiornato lo stato di tapparelle e relè.

    data = {ifd: dispositivo}; ogni dispositivo ha "kind" ("cover"/"switch").
    """

    def __init__(self, hass: HomeAssistant, api: CherubiniMetaApi) -> None:
        super().__init__(
            hass, _LOGGER, name=DOMAIN,
            update_interval=timedelta(seconds=DEFAULT_SCAN_INTERVAL),
        )
        self.api = api

    async def _async_update_data(self) -> dict:
        try:
            devices = await self.api.get_devices()
        except CherubiniApiError as err:
            raise UpdateFailed(str(err)) from err
        return {d["ifd"]: d for d in devices if d.get("ifd")}

    def of_kind(self, kind: str) -> dict:
        """Sottoinsieme {ifd: dispositivo} di un tipo."""
        return {ifd: d for ifd, d in (self.data or {}).items()
                if d.get("kind") == kind}
