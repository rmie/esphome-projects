"""Sensor platform for MCZ Maestro."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    UnitOfMass,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolume,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, STOVE_STATES
from .coordinator import MaestroCoordinator
from .entity import MaestroEntity


@dataclass(frozen=True, kw_only=True)
class MaestroSensorDescription(SensorEntityDescription):
    key: str


SENSOR_DESCRIPTIONS: tuple[MaestroSensorDescription, ...] = (
    MaestroSensorDescription(
        key="Stove_State",
        name="Stove State",
        icon="mdi:fire",
    ),
    MaestroSensorDescription(
        key="Fume_Temperature",
        name="Fume Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:thermometer-high",
    ),
    MaestroSensorDescription(
        key="Ambient_Temperature",
        name="Ambient Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    MaestroSensorDescription(
        key="Boiler_Temperature",
        name="Boiler Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:water-thermometer",
    ),
    MaestroSensorDescription(
        key="Puffer_Temperature",
        name="Puffer Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    MaestroSensorDescription(
        key="Return_Temperature",
        name="Return Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    MaestroSensorDescription(
        key="Temperature_Motherboard",
        name="Motherboard Temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="RPM_Fam_Fume",
        name="Fume Fan RPM",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fan",
    ),
    MaestroSensorDescription(
        key="RPM_WormWheel_Live",
        name="Worm Wheel RPM (live)",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:cog",
    ),
    MaestroSensorDescription(
        key="RPM_WormWheel_Set",
        name="Worm Wheel RPM (set)",
        native_unit_of_measurement=REVOLUTIONS_PER_MINUTE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:cog-outline",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="Pump_PWM",
        name="Pump PWM",
        native_unit_of_measurement="%",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:pump",
    ),
    MaestroSensorDescription(
        key="Brazier",
        name="Brazier",
        icon="mdi:pot",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="3WayValve",
        name="3-Way Valve",
        icon="mdi:pipe-valve",
    ),
    MaestroSensorDescription(
        key="Total_Operating_Hours",
        name="Total Operating Hours",
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:clock-outline",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="Hours_To_Service",
        name="Hours To Service",
        native_unit_of_measurement="h",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:wrench-clock",
    ),
    MaestroSensorDescription(
        key="Number_Of_Ignitions",
        name="Number Of Ignitions",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:fire-circle",
    ),
    MaestroSensorDescription(
        key="Minutes_To_Switch_Off",
        name="Minutes To Switch Off",
        native_unit_of_measurement="min",
        icon="mdi:timer-off-outline",
    ),
    MaestroSensorDescription(
        key="Candle_Condition",
        name="Candle Condition",
        icon="mdi:candle",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="Pellet_Sensor",
        name="Pellet Sensor",
        icon="mdi:grain",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="FirmwareVersion",
        name="Firmware Version",
        icon="mdi:chip",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="DatabaseID",
        name="Database ID",
        icon="mdi:identifier",
        entity_registry_enabled_default=False,
    ),
    # Pellet Consumption & Hopper Tracking
    MaestroSensorDescription(
        key="Pellet_Total_Rotations",
        name="Total Feeder Rotations",
        native_unit_of_measurement="rotations",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:counter",
    ),
    MaestroSensorDescription(
        key="Pellet_Fed_Rotations",
        name="Pellet-Delivering Rotations",
        native_unit_of_measurement="rotations",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:rotate-right",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="Pellet_Rotations_Since_Refill",
        name="Rotations Since Refill",
        native_unit_of_measurement="rotations",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:rotate-right",
    ),
    MaestroSensorDescription(
        key="Pellet_Dry_Rotations_Since_Refill",
        name="Dry-Spin Rotations Since Refill",
        native_unit_of_measurement="rotations",
        state_class=SensorStateClass.TOTAL,
        icon="mdi:rotate-orbit",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="Pellet_Total_Pellets",
        name="Total Pellets Consumed",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:fireplace",
    ),
    MaestroSensorDescription(
        key="Pellet_Total_Energy",
        name="Total Pellet Energy",
        native_unit_of_measurement="kWh",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:fireplace",
    ),
    MaestroSensorDescription(
        key="Pellet_Total_Gas_Equivalent",
        name="Total Pellet Gas Equivalent",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.GAS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:gas-cylinder",
    ),
    MaestroSensorDescription(
        key="Pellet_Hopper_Level",
        name="Pellet Hopper Level",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:silo",
    ),
    MaestroSensorDescription(
        key="Pellet_Remaining_Weight",
        name="Pellet Remaining Weight",
        native_unit_of_measurement=UnitOfMass.KILOGRAMS,
        device_class=SensorDeviceClass.WEIGHT,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:weight-kilogram",
    ),
    MaestroSensorDescription(
        key="Pellet_Burn_Rate",
        name="Pellet Burn Rate",
        native_unit_of_measurement="kg/h",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:fire-alert",
    ),
    MaestroSensorDescription(
        key="Pellet_Time_Remaining",
        name="Pellet Time Remaining",
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:timer-sand",
    ),
    MaestroSensorDescription(
        key="Pellet_Last_Refill",
        name="Last Pellet Refill",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:calendar-check",
    ),
    MaestroSensorDescription(
        key="Pellet_Empty_Detected_At",
        name="Pellet Empty Detected At",
        device_class=SensorDeviceClass.TIMESTAMP,
        icon="mdi:fire-off",
        entity_registry_enabled_default=False,
    ),
    MaestroSensorDescription(
        key="Pellet_KG_Per_Rotation",
        name="Pellet Feed per Rotation",
        native_unit_of_measurement="g/rotation",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:scale-balance",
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
        MaestroSensor(coordinator, desc) for desc in SENSOR_DESCRIPTIONS
    )


class MaestroSensor(MaestroEntity, SensorEntity):
    entity_description: MaestroSensorDescription

    def __init__(
        self,
        coordinator: MaestroCoordinator,
        description: MaestroSensorDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_name = description.name

    @property
    def native_value(self) -> Any:
        raw = self._state_value()
        if raw is None:
            return None
        # Translate Stove_State integer to human-readable string
        if self._key == "Stove_State":
            return STOVE_STATES.get(raw, f"Unknown ({raw})")
        if self._key == "Pellet_Last_Refill":
            try:
                return datetime.fromisoformat(str(raw))
            except Exception:
                return None
        if self._key == "Pellet_Empty_Detected_At":
            try:
                return datetime.fromisoformat(str(raw))
            except Exception:
                return None
        return raw
