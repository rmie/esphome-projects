"""Base entity for MCZ Maestro."""
from __future__ import annotations

from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MaestroCoordinator


class MaestroEntity(CoordinatorEntity[MaestroCoordinator]):
    """Base class for all MCZ Maestro entities."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: MaestroCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._key = key
        self._attr_translation_key = key.lower()
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.config_entry.entry_id)},
            name="MCZ Pellet Stove",
            manufacturer="MCZ",
            model="Maestro",
        )

    @property
    def available(self) -> bool:
        return self.coordinator.available and super().available

    def _state_value(self, key: str | None = None):
        """Return a value from the latest coordinator data."""
        data = self.coordinator.data or {}
        return data.get(key or self._key)
