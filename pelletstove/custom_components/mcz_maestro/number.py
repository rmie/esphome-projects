"""Number platform for MCZ Maestro — temperature setpoints, power level, and pellet tracking settings."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MaestroCoordinator
from .entity import MaestroEntity


@dataclass(frozen=True, kw_only=True)
class MaestroNumberDescription(NumberEntityDescription):
    key: str
    command_name: str | None = None


NUMBER_DESCRIPTIONS: tuple[MaestroNumberDescription, ...] = (
    MaestroNumberDescription(
        key="Temperature_Setpoint",
        name="Temperature Setpoint",
        native_min_value=5.0,
        native_max_value=40.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        mode=NumberMode.BOX,
        command_name="Temperature_Setpoint",
        icon="mdi:thermometer",
    ),
    MaestroNumberDescription(
        key="Boiler_Setpoint",
        name="Boiler Setpoint",
        native_min_value=10.0,
        native_max_value=80.0,
        native_step=0.5,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=NumberDeviceClass.TEMPERATURE,
        mode=NumberMode.BOX,
        command_name="Boiler_Setpoint",
        icon="mdi:water-thermometer-outline",
    ),
    MaestroNumberDescription(
        key="Power_Level",
        name="Power Level",
        native_min_value=1,
        native_max_value=5,
        native_step=1,
        mode=NumberMode.SLIDER,
        command_name="Power_Level",
        icon="mdi:fire",
    ),
    MaestroNumberDescription(
        key="Pellet_Hopper_Capacity",
        name="Pellet Hopper Capacity",
        native_min_value=3.0,
        native_max_value=30.0,
        native_step=0.5,
        mode=NumberMode.BOX,
        native_unit_of_measurement="kg",
        icon="mdi:silo",
        entity_registry_enabled_default=False,
    ),
    MaestroNumberDescription(
        key="Pellet_Refill_Amount",
        name="Pellet Refill Amount",
        native_min_value=0.5,
        native_max_value=30.0,
        native_step=0.5,
        mode=NumberMode.BOX,
        native_unit_of_measurement="kg",
        icon="mdi:bag-personal",
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: MaestroCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MaestroNumber(coordinator, desc) for desc in NUMBER_DESCRIPTIONS
    )


class MaestroNumber(MaestroEntity, NumberEntity):
    entity_description: MaestroNumberDescription

    def __init__(
        self,
        coordinator: MaestroCoordinator,
        description: MaestroNumberDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_name = description.name

    @property
    def native_value(self) -> float | None:
        if self._key == "Pellet_Hopper_Capacity":
            return self.coordinator.hopper_capacity_kg
        if self._key == "Pellet_Refill_Amount":
            return self.coordinator.refill_amount_kg
        val = self._state_value()
        if val is None:
            return None
        return float(val)

    async def async_set_native_value(self, value: float) -> None:
        if self._key == "Pellet_Hopper_Capacity":
            await self.coordinator.async_set_hopper_capacity(value)
            return
        if self._key == "Pellet_Refill_Amount":
            await self.coordinator.async_set_refill_amount(value)
            return
        if self.entity_description.command_name:
            self.coordinator.send_command(self.entity_description.command_name, value)
