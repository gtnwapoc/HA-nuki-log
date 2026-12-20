"""Gemeinsame Hilfen für Aktionen und WebSocket-Befehle."""

from __future__ import annotations

from datetime import datetime, time
from typing import TYPE_CHECKING, Any, Optional

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util

from .api import NukiAuthError, NukiError, NukiPermissionError, NukiRequestError
from .const import DOMAIN
from .keypad import CodeValidationError

if TYPE_CHECKING:
    from .codes import NukiCodeManager


def managers(hass: HomeAssistant) -> list["NukiCodeManager"]:
    result = []
    for entry in hass.config_entries.async_entries(DOMAIN):
        runtime = getattr(entry, "runtime_data", None)
        manager = getattr(runtime, "manager", None)
        if manager is not None:
            result.append(manager)
    return result


def first_manager(hass: HomeAssistant) -> "NukiCodeManager":
    found = managers(hass)
    if not found:
        raise ServiceValidationError(
            "Die Code-Verwaltung ist nicht aktiviert (Optionen der Integration Nuki Protokoll)."
        )
    return found[0]


def manager_for_code(hass: HomeAssistant, code_id: str) -> "NukiCodeManager":
    found = managers(hass)
    for manager in found:
        if manager.find(code_id) is not None:
            return manager
    return first_manager(hass)


def manager_for_locks(hass: HomeAssistant, smartlock_ids: Optional[list[int]]) -> "NukiCodeManager":
    if smartlock_ids:
        for manager in managers(hass):
            if all(int(i) in manager.locks for i in smartlock_ids):
                return manager
    return first_manager(hass)


def to_aware(value: Any) -> Optional[datetime]:
    """datetime oder ISO-String -> datetime mit Zeitzone (naiv = HA-Ortszeit)."""
    if value in (None, ""):
        return None
    if isinstance(value, str):
        parsed = dt_util.parse_datetime(value)
        if parsed is None:
            raise ServiceValidationError(f"Ungültiges Datum: {value}")
        value = parsed
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt_util.get_default_time_zone())
    return value


def to_hhmm(value: Any) -> Optional[str]:
    if value in (None, ""):
        return None
    if isinstance(value, time):
        return value.strftime("%H:%M")
    return str(value)[:5]


def translate_error(err: Exception) -> HomeAssistantError:
    if isinstance(err, CodeValidationError):
        return ServiceValidationError(str(err))
    if isinstance(err, NukiAuthError):
        return HomeAssistantError(
            "Der Nuki-Token darf die Keypad-Codes nicht lesen. Bitte einen Token mit der "
            "Berechtigung „Smartlock-Berechtigungen verwalten“ hinterlegen."
        )
    if isinstance(err, NukiPermissionError):
        return HomeAssistantError(
            "Der Nuki-Token darf keine Codes ändern. Bitte einen Token mit der Berechtigung "
            "„Smartlock-Berechtigungen verwalten“ hinterlegen."
        )
    if isinstance(err, NukiRequestError):
        return HomeAssistantError(f"Nuki hat die Änderung abgelehnt: {err}")
    if isinstance(err, NukiError):
        return HomeAssistantError(str(err))
    return HomeAssistantError(str(err))
