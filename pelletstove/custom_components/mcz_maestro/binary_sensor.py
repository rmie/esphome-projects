"""Binary sensor platform for MCZ Maestro."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MaestroCoordinator
from .entity import MaestroEntity


@dataclass(frozen=True, kw_only=True)
class MaestroBinarySensorDescription(BinarySensorEntityDescription):
    key: str


BINARY_SENSOR_DESCRIPTIONS: tuple[MaestroBinarySensorDescription, ...] = (
    MaestroBinarySensorDescription(
        key="Connected",
        name="Stove Connected",
        device_class=BinarySensorDeviceClass.CONNECTIVITY,
    ),
    MaestroBinarySensorDescription(
        key="Power",
        name="Stove On",
        device_class=BinarySensorDeviceClass.RUNNING,
        icon="mdi:fire",
    ),
    MaestroBinarySensorDescription(
        key="Diagnostics",
        name="Diagnostics Mode",
        icon="mdi:tools",
        entity_registry_enabled_default=False,
    ),
    MaestroBinarySensorDescription(
        key="Pellet_Empty",
        name="Pellet Hopper Empty",
        device_class=BinarySensorDeviceClass.PROBLEM,
        icon="mdi:fire-off",
    ),
    MaestroBinarySensorDescription(
        key="Stove_Released",
        name="Stove Released",
        icon="mdi:swap-horizontal",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: MaestroCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MaestroBinarySensor(coordinator, desc) for desc in BINARY_SENSOR_DESCRIPTIONS
    )


class MaestroBinarySensor(MaestroEntity, BinarySensorEntity):
    entity_description: MaestroBinarySensorDescription

    def __init__(
        self,
        coordinator: MaestroCoordinator,
        description: MaestroBinarySensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_name = description.name

    @property
    def available(self) -> bool:
        # Connectivity/release sensors stay available so handoff state is always visible
        if self._key in ("Connected", "Stove_Released"):
            return True
        return super().available

    @property
    def is_on(self) -> bool | None:
        if self._key == "Connected":
            return self.coordinator.client_connected
        if self._key == "Stove_Released":
            return self.coordinator.stove_released
        val = self._state_value()
        if val is None:
            return None
        return bool(val)
