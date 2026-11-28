"""Switch platform for MCZ Maestro — Power, Eco, Silent, Active, Chronostat."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MaestroCoordinator
from .entity import MaestroEntity


@dataclass(frozen=True, kw_only=True)
class MaestroSwitchDescription(SwitchEntityDescription):
    key: str
    command_name: str  # name used in CMD_ID / send_command


SWITCH_DESCRIPTIONS: tuple[MaestroSwitchDescription, ...] = (
    MaestroSwitchDescription(
        key="Power",
        name="Power",
        icon="mdi:power",
        command_name="Power",
    ),
    MaestroSwitchDescription(
        key="Eco_Mode",
        name="Eco Mode",
        icon="mdi:leaf",
        command_name="Eco_Mode",
    ),
    MaestroSwitchDescription(
        key="Silent_Mode",
        name="Silent Mode",
        icon="mdi:volume-off",
        command_name="Silent_Mode",
    ),
    MaestroSwitchDescription(
        key="Active_Mode",
        name="Active Mode",
        icon="mdi:thermometer-auto",
        command_name="Active_Mode",
    ),
    MaestroSwitchDescription(
        key="Chronostat",
        name="Chronostat",
        icon="mdi:calendar-clock",
        command_name="Chronostat",
    ),
    MaestroSwitchDescription(
        key="Sound_Effects",
        name="Sound Effects",
        icon="mdi:music-note",
        command_name="Sound_Effects",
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
        MaestroSwitch(coordinator, desc) for desc in SWITCH_DESCRIPTIONS
    )


class MaestroSwitch(MaestroEntity, SwitchEntity):
    entity_description: MaestroSwitchDescription

    def __init__(
        self,
        coordinator: MaestroCoordinator,
        description: MaestroSwitchDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_name = description.name

    @property
    def is_on(self) -> bool | None:
        val = self._state_value()
        if val is None:
            return None
        return bool(val)

    async def async_turn_on(self, **kwargs) -> None:
        self.coordinator.send_command(self.entity_description.command_name, 1)

    async def async_turn_off(self, **kwargs) -> None:
        self.coordinator.send_command(self.entity_description.command_name, 0)
