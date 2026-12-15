"""MCZ Maestro HA integration — entry point."""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import DOMAIN
from .coordinator import MaestroCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor", "switch", "number", "select", "binary_sensor", "button"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up MCZ Maestro from a config entry."""
    coordinator = MaestroCoordinator(hass, entry)

    try:
        await coordinator.async_connect()
    except Exception as exc:
        raise ConfigEntryNotReady(f"Cannot connect to stove: {exc}") from exc

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    if not hass.services.has_service(DOMAIN, "refill_pellets"):

        async def _async_refill_pellets(call) -> None:
            kg = call.data.get("kg")
            for coord in hass.data.get(DOMAIN, {}).values():
                await coord.async_refill_pellets(kg)

        hass.services.async_register(
            DOMAIN, "refill_pellets", _async_refill_pellets
        )

    if not hass.services.has_service(DOMAIN, "release_stove"):

        async def _async_release_stove(call) -> None:
            for coord in hass.data.get(DOMAIN, {}).values():
                await coord.async_release_stove()

        hass.services.async_register(
            DOMAIN, "release_stove", _async_release_stove
        )

    if not hass.services.has_service(DOMAIN, "resume_stove"):

        async def _async_resume_stove(call) -> None:
            for coord in hass.data.get(DOMAIN, {}).values():
                await coord.async_resume_stove()

        hass.services.async_register(
            DOMAIN, "resume_stove", _async_resume_stove
        )

    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    coordinator: MaestroCoordinator = hass.data[DOMAIN][entry.entry_id]
    await coordinator.async_disconnect()

    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)
