"""Button platform for MCZ Maestro — Refill Pellets."""
from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .coordinator import MaestroCoordinator
from .entity import MaestroEntity


@dataclass(frozen=True, kw_only=True)
class MaestroButtonDescription(ButtonEntityDescription):
    key: str


BUTTON_DESCRIPTIONS: tuple[MaestroButtonDescription, ...] = (
    MaestroButtonDescription(
        key="refill_pellets",
        name="Refill Pellets",
        icon="mdi:package-variant-closed-plus",
    ),
    MaestroButtonDescription(
        key="clear_pellet_empty",
        name="Pellet Hopper Not Empty",
        icon="mdi:fire-check",
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: MaestroCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        MaestroButton(coordinator, desc) for desc in BUTTON_DESCRIPTIONS
    )


class MaestroButton(MaestroEntity, ButtonEntity):
    entity_description: MaestroButtonDescription

    def __init__(
        self,
        coordinator: MaestroCoordinator,
        description: MaestroButtonDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._attr_name = description.name

    async def async_press(self) -> None:
        """Handle button press."""
        if self._key == "refill_pellets":
            await self.coordinator.async_refill_pellets()
        elif self._key == "clear_pellet_empty":
            await self.coordinator.async_clear_pellet_empty()
