"""Piattaforma switch per i relè Z-Wave (COMMAND_CLASS_SWITCH_BINARY)."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later

from .const import DOMAIN
from .entity import CherubiniEntity

# il gateway rilegge lo stato del nodo dopo il comando (l'app usa
# firstDelay 1000 ms): rinfresco poco dopo, non subito
REFRESH_DELAY = 2


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry,
                            async_add_entities: AddEntitiesCallback) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]
    gw = entry.unique_id or entry.entry_id
    async_add_entities(
        CherubiniSwitch(coordinator, gw, ifd, data)
        for ifd, data in coordinator.of_kind("switch").items()
    )


class CherubiniSwitch(CherubiniEntity, SwitchEntity):
    """Un relè Z-Wave on/off (es. META A510088 dry contact ZRX).

    Se il relè è configurato con spegnimento automatico (impulso per un
    cancello), "accendi" dà l'impulso e lo stato torna a spento da solo al
    refresh successivo.
    """

    def __init__(self, coordinator, gw, ifd, data) -> None:
        super().__init__(coordinator, ifd, data, gw)
        self._attr_unique_id = f"cherubini_{gw}_{ifd}_switch"
        self._attr_name = None
        self._unsub_refresh = None

    @property
    def is_on(self) -> bool | None:
        return self._data.get("is_on")

    async def _set(self, on: bool) -> None:
        await self.coordinator.api.switch_binary_set(
            self._ifd, on, self._data.get("duration"))
        # stato ottimistico, poi conferma dal gateway
        if self._ifd in self.coordinator.data:
            self.coordinator.data[self._ifd]["is_on"] = on
        self.async_write_ha_state()
        self._schedule_refresh()

    def _schedule_refresh(self) -> None:
        if self._unsub_refresh:
            self._unsub_refresh()
        self._unsub_refresh = async_call_later(
            self.hass, REFRESH_DELAY, self._delayed_refresh)

    async def _delayed_refresh(self, _now) -> None:
        self._unsub_refresh = None
        await self.coordinator.async_request_refresh()

    async def async_will_remove_from_hass(self) -> None:
        if self._unsub_refresh:
            self._unsub_refresh()
            self._unsub_refresh = None
        await super().async_will_remove_from_hass()

    async def async_turn_on(self, **kwargs) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set(False)
