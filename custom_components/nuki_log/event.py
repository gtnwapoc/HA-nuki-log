"""Event-Entität: löst für jeden neuen Protokolleintrag ein Ereignis aus."""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import NukiLogCoordinator
from .entity import NukiLogEntity
from .log_entry import EVENT_TYPES


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: NukiLogCoordinator = entry.runtime_data.log
    async_add_entities(
        NukiActivityEvent(coordinator, smartlock_id) for smartlock_id in coordinator.data
    )


class NukiActivityEvent(NukiLogEntity, EventEntity):
    """Ereignis pro Vorgang; event_type = Aktion, Attribute enthalten den Benutzer."""

    _attr_event_types = EVENT_TYPES

    def __init__(self, coordinator: NukiLogCoordinator, smartlock_id: int) -> None:
        super().__init__(coordinator, smartlock_id, "activity")

    @callback
    def _handle_coordinator_update(self) -> None:
        lock = self.lock_log
        if lock is None or not lock.new_entries:
            # Nur Verfügbarkeit aktualisieren, kein neues Ereignis.
            self.async_write_ha_state()
            return
        lang = self.language
        for entry in lock.new_entries:
            self._trigger_event(entry.action_key, entry.as_dict(lang))
            self.async_write_ha_state()
