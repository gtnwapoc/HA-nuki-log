"""Nuki Protokoll: Aktivitätsprotokoll und Keypad-Codes der Nuki Web API."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import NukiWebApi
from .codes import NukiCodeManager, NukiCodesCoordinator
from .const import CONF_API_TOKEN, CONF_MANAGE_CODES, DOMAIN
from .coordinator import NukiLogCoordinator
from .panel import async_register_panel, async_unregister_panel
from .services import async_register_services
from .websocket import async_register_websocket

PLATFORMS = [Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class NukiRuntimeData:
    """Laufzeitdaten eines Config-Entries."""

    log: NukiLogCoordinator
    codes: NukiCodesCoordinator | None = None
    manager: NukiCodeManager | None = None


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Aktionen und WebSocket-Befehle einmalig registrieren."""
    async_register_services(hass)
    async_register_websocket(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Integration einrichten."""
    api = NukiWebApi(async_get_clientsession(hass), entry.data[CONF_API_TOKEN])
    log = NukiLogCoordinator(hass, entry, api)
    await log.async_config_entry_first_refresh()
    runtime = NukiRuntimeData(log=log)

    if entry.options.get(CONF_MANAGE_CODES, False):
        codes = NukiCodesCoordinator(hass, entry, api)
        await codes.async_refresh()  # Fehler hier blockieren das Protokoll nicht
        runtime.codes = codes
        runtime.manager = NukiCodeManager(hass, api, codes, log)
        await async_register_panel(hass)

    entry.runtime_data = runtime
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Integration entladen."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded and getattr(entry.runtime_data, "manager", None) is not None:
        others = [
            e for e in hass.config_entries.async_entries(DOMAIN)
            if e.entry_id != entry.entry_id
            and getattr(getattr(e, "runtime_data", None), "manager", None) is not None
        ]
        if not others:
            async_unregister_panel(hass)
    return unloaded


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Nach Änderung der Optionen neu laden."""
    await hass.config_entries.async_reload(entry.entry_id)
