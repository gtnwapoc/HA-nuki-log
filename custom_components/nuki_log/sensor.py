"""Sensoren: letzte Aktivität, letzter Benutzer, Zeitpunkt."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CONF_HISTORY_SIZE, DEFAULT_HISTORY_SIZE
from .coordinator import NukiLogCoordinator
from .entity import NukiLogEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: NukiLogCoordinator = entry.runtime_data.log
    history_size = int(entry.options.get(CONF_HISTORY_SIZE, DEFAULT_HISTORY_SIZE))
    entities: list[SensorEntity] = []
    for smartlock_id in coordinator.data:
        entities.append(NukiLastActivitySensor(coordinator, smartlock_id, history_size))
        entities.append(NukiLastUserSensor(coordinator, smartlock_id))
        entities.append(NukiLastActivityTimeSensor(coordinator, smartlock_id))
    async_add_entities(entities)


class NukiLastActivitySensor(NukiLogEntity, SensorEntity):
    """Letzter Vorgang als Text, Protokoll als Attribut 'entries'."""

    # Die Liste ändert sich mit jedem Vorgang; nicht in die Recorder-DB schreiben.
    _unrecorded_attributes = frozenset({"entries"})

    def __init__(
        self, coordinator: NukiLogCoordinator, smartlock_id: int, history_size: int
    ) -> None:
        super().__init__(coordinator, smartlock_id, "last_activity")
        self._history_size = history_size

    @property
    def native_value(self) -> str | None:
        lock = self.lock_log
        if lock is None or lock.latest is None:
            return None
        return lock.latest.summary(self.language)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        lock = self.lock_log
        if lock is None:
            return {}
        lang = self.language
        attrs: dict[str, Any] = {}
        if lock.latest is not None:
            attrs.update(lock.latest.as_dict(lang))
        attrs["entries"] = [e.as_dict(lang) for e in lock.entries[: self._history_size]]
        return attrs


class NukiLastUserSensor(NukiLogEntity, SensorEntity):
    """Wer hat den letzten Vorgang ausgelöst (nur Vorgänge mit Berechtigung)."""

    def __init__(self, coordinator: NukiLogCoordinator, smartlock_id: int) -> None:
        super().__init__(coordinator, smartlock_id, "last_user")

    def _latest_with_user(self):
        lock = self.lock_log
        if lock is None:
            return None
        return next((e for e in lock.entries if e.has_user), None)

    @property
    def native_value(self) -> str | None:
        entry = self._latest_with_user()
        return entry.name if entry else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        entry = self._latest_with_user()
        return entry.as_dict(self.language) if entry else {}


class NukiLastActivityTimeSensor(NukiLogEntity, SensorEntity):
    """Zeitpunkt des letzten Vorgangs."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP

    def __init__(self, coordinator: NukiLogCoordinator, smartlock_id: int) -> None:
        super().__init__(coordinator, smartlock_id, "last_activity_time")

    @property
    def native_value(self) -> datetime | None:
        lock = self.lock_log
        if lock is None or lock.latest is None:
            return None
        return lock.latest.date
