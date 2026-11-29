"""Entity base condivisa."""
from __future__ import annotations
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN
from .coordinator import CherubiniCoordinator


class CherubiniEntity(CoordinatorEntity[CherubiniCoordinator]):
    """Base per le entità di un dispositivo (tapparella 433 o relè Z-Wave)."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CherubiniCoordinator, ifd: str, data: dict,
                 gw: str | None = None) -> None:
        super().__init__(coordinator)
        self._ifd = ifd
        if data.get("kind") == "switch":
            self._base_name = data["name"]
            model = "META Z-Wave Switch"
            # l'if_desc Z-Wave è nodo<<24 | endpoint<<16 | command class
            # (117506085 = 0x07010025 = nodo 7, ep 1, CC 0x25): due gateway
            # con lo stesso node id darebbero lo stesso identificativo e HA
            # fonderebbe i due dispositivi -> lo prefissiamo col gateway.
            ident = f"{gw}_{ifd}" if gw else str(ifd)
        else:
            self._base_name = f"Tapparella {data['name']}"
            model = "META 433 Tapparella"
            ident = ifd  # invariato: è l'identificativo già registrato
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, ident)},
            name=self._base_name,
            manufacturer="Cherubini",
            model=model,
        )

    @property
    def _data(self) -> dict:
        return self.coordinator.data.get(self._ifd, {})

    @property
    def available(self) -> bool:
        return super().available and self._ifd in self.coordinator.data
