"""Coordinator: fragt regelmäßig das Nuki-Aktivitätsprotokoll ab."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import NukiAuthError, NukiError, NukiWebApi
from .const import (
    CONF_SCAN_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    EVENT_NUKI_LOG,
    LOG_FETCH_LIMIT,
    LOGGER,
)
from .log_entry import NukiLogEntry

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry


@dataclass
class NukiLockLog:
    """Protokoll eines Geräts."""

    smartlock_id: int
    name: str
    device_type: int
    entries: list[NukiLogEntry] = field(default_factory=list)
    # Einträge, die seit der letzten Abfrage neu hinzugekommen sind (älteste zuerst).
    new_entries: list[NukiLogEntry] = field(default_factory=list)

    @property
    def latest(self) -> NukiLogEntry | None:
        return self.entries[0] if self.entries else None


class NukiLogCoordinator(DataUpdateCoordinator[dict[int, NukiLockLog]]):
    """Lädt Geräte und Protokolle und meldet neue Einträge."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: NukiWebApi) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
        )
        self.api = api
        # Bereits bekannte Log-IDs pro Gerät; None = noch nie geladen.
        self._seen: dict[int, set[str]] = {}

    async def _async_update_data(self) -> dict[int, NukiLockLog]:
        try:
            locks = await self.api.get_smartlocks()
            result: dict[int, NukiLockLog] = {}
            for lock in locks:
                smartlock_id = lock.get("smartlockId")
                if smartlock_id is None:
                    continue
                raw = await self.api.get_log(smartlock_id, LOG_FETCH_LIMIT)
                entries = [NukiLogEntry.from_api(r) for r in raw]
                entries = [e for e in entries if e.id]
                entries.sort(
                    key=lambda e: e.date.timestamp() if e.date else 0, reverse=True
                )
                result[smartlock_id] = NukiLockLog(
                    smartlock_id=smartlock_id,
                    name=str(lock.get("name") or f"Nuki {smartlock_id}"),
                    device_type=int(lock.get("type") or 0),
                    entries=entries,
                )
        except NukiAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except NukiError as err:
            raise UpdateFailed(str(err)) from err

        for lock_log in result.values():
            lock_log.new_entries = self._detect_new(lock_log)
            for entry in lock_log.new_entries:
                self._fire_event(lock_log, entry)

        return result

    def _detect_new(self, lock_log: NukiLockLog) -> list[NukiLogEntry]:
        """Neue Einträge ermitteln. Beim ersten Laden gilt alles als bekannt."""
        current_ids = {e.id for e in lock_log.entries}
        seen = self._seen.get(lock_log.smartlock_id)
        self._seen[lock_log.smartlock_id] = current_ids
        if seen is None:
            return []
        new = [e for e in lock_log.entries if e.id not in seen]
        new.reverse()  # chronologisch, älteste zuerst
        return new

    def _fire_event(self, lock_log: NukiLockLog, entry: NukiLogEntry) -> None:
        lang = self.hass.config.language
        self.hass.bus.async_fire(
            EVENT_NUKI_LOG,
            {
                "smartlock_id": lock_log.smartlock_id,
                "lock_name": lock_log.name,
                "message": entry.summary(lang),
                **entry.as_dict(lang),
            },
        )
