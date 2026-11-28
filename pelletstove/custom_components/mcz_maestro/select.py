"""Select platform for MCZ Maestro — Profile, Control Mode, Fan Mode."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.select import SelectEntity, SelectEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MaestroCoordinator
from .entity import MaestroEntity


@dataclass(frozen=True, kw_only=True)
class MaestroSelectDescription(SelectEntityDescription):
    key: str
    command_name: str
    options_map: dict  # display label -> wire value
    reverse_map: dict  # wire value -> display label (auto-built)


def _make_select(key, name, command_name, options_map, **kwargs) -> MaestroSelectDescription:
    reverse = {v: k for k, v in options_map.items()}
    return MaestroSelectDescription(
        key=key,
        name=name,
        command_name=command_name,
        options=list(options_map.keys()),
        options_map=options_map,
        reverse_map=reverse,
        **kwargs,
    )


FAN_OPTIONS = {
    "Off": 0,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "Auto": 6,
}

SELECT_DESCRIPTIONS: tuple[MaestroSelectDescription, ...] = (
    _make_select(
        key="Fan_State",
        name="Fan Mode",
        command_name="Fan_State",
        options_map=FAN_OPTIONS,
        icon="mdi:fan",
    ),
    _make_select(
        key="DuctedFan1",
        name="Ducted Fan 1",
        command_name="DuctedFan1",
        options_map=FAN_OPTIONS,
        icon="mdi:fan-chevron-right",
        entity_registry_enabled_default=False,
    ),
    _make_select(
        key="DuctedFan2",
        name="Ducted Fan 2",
        command_name="DuctedFan2",
        options_map=FAN_OPTIONS,
        icon="mdi:fan-chevron-double-right",
        entity_registry_enabled_default=False,
    ),
    _make_select(
        key="Profile",
        name="Profile",
        command_name="Profile",
        options_map={
            "Manual": 0,
            "Dynamic": 1,
            "Overnight": 2,
            "Comfort": 3,
            "Power": 4,
        },
        icon="mdi:tune",
    ),
    _make_select(
        key="Control_Mode",
        name="Control Mode",
        command_name="Control_Mode",
        options_map={
            "Manual": 0,
            "Automatic": 1,
        },
        icon="mdi:cog-transfer",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: MaestroCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MaestroSelect(coordinator, desc) for desc in SELECT_DESCRIPTIONS
    )


class MaestroSelect(MaestroEntity, SelectEntity):
    entity_description: MaestroSelectDescription

    def __init__(
        self,
        coordinator: MaestroCoordinator,
        description: MaestroSelectDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_name = description.name
        self._attr_options = description.options

    @property
    def current_option(self) -> str | None:
        val = self._state_value()
        if val is None:
            return None
        return self.entity_description.reverse_map.get(val, str(val))

    async def async_select_option(self, option: str) -> None:
        wire_val = self.entity_description.options_map.get(option)
        if wire_val is None:
            return
        self.coordinator.send_command(self.entity_description.command_name, wire_val)
