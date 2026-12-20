"""HA-Aktionen für Keypad-Codes (nur für Admins)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .helpers import (
    first_manager,
    manager_for_code,
    manager_for_locks,
    to_aware,
    to_hhmm,
    translate_error,
)
from .keypad import WEEKDAYS

SERVICE_LIST = "list_keypad_codes"
SERVICE_CREATE = "create_keypad_code"
SERVICE_UPDATE = "update_keypad_code"
SERVICE_DELETE = "delete_keypad_code"

_WEEKDAYS = vol.All(cv.ensure_list, [vol.In(WEEKDAYS)])
_CODE = vol.All(vol.Coerce(str), vol.Match(r"^\d{6}$"))

LIST_SCHEMA = vol.Schema(
    {
        vol.Optional("smartlock_id"): vol.Coerce(int),
        vol.Optional("include_code", default=True): cv.boolean,
    }
)

CREATE_SCHEMA = vol.Schema(
    {
        vol.Required("name"): vol.All(cv.string, vol.Length(min=1, max=32)),
        vol.Optional("code"): _CODE,
        vol.Optional("smartlock_ids"): vol.All(cv.ensure_list, [vol.Coerce(int)]),
        vol.Optional("valid_from"): cv.datetime,
        vol.Optional("valid_until"): cv.datetime,
        vol.Optional("weekdays"): _WEEKDAYS,
        vol.Optional("time_from"): cv.time,
        vol.Optional("time_until"): cv.time,
    }
)

UPDATE_SCHEMA = vol.Schema(
    {
        vol.Required("code_id"): cv.string,
        vol.Optional("name"): vol.All(cv.string, vol.Length(min=1, max=32)),
        vol.Optional("code"): _CODE,
        vol.Optional("enabled"): cv.boolean,
        vol.Optional("valid_from"): cv.datetime,
        vol.Optional("valid_until"): cv.datetime,
        vol.Optional("clear_validity", default=False): cv.boolean,
        vol.Optional("weekdays"): _WEEKDAYS,
        vol.Optional("time_from"): cv.time,
        vol.Optional("time_until"): cv.time,
        vol.Optional("clear_times", default=False): cv.boolean,
    }
)

DELETE_SCHEMA = vol.Schema({vol.Required("code_id"): cv.string})


async def _require_admin(hass: HomeAssistant, call: ServiceCall) -> None:
    user_id = call.context.user_id
    if user_id is None:
        return  # Automationen/Skripte laufen ohne Benutzer
    user = await hass.auth.async_get_user(user_id)
    if user is None or not user.is_admin:
        raise Unauthorized(context=call.context)


def async_register_services(hass: HomeAssistant) -> None:
    if hass.services.has_service(DOMAIN, SERVICE_CREATE):
        return

    async def list_codes(call: ServiceCall) -> ServiceResponse:
        await _require_admin(hass, call)
        manager = first_manager(hass)
        try:
            codes = await manager.async_list()
        except Exception as err:  # noqa: BLE001
            raise translate_error(err) from err
        sid = call.data.get("smartlock_id")
        include = call.data["include_code"]
        return {
            "codes": [
                {**c.as_dict(include_code=include), "lock_name": manager.lock_name(c.smartlock_id)}
                for c in codes
                if sid is None or c.smartlock_id == sid
            ]
        }

    async def create_code(call: ServiceCall) -> ServiceResponse:
        await _require_admin(hass, call)
        data = call.data
        manager = manager_for_locks(hass, data.get("smartlock_ids"))
        try:
            return await manager.async_create(
                name=data["name"],
                code=data.get("code"),
                smartlock_ids=data.get("smartlock_ids"),
                valid_from=to_aware(data.get("valid_from")),
                valid_until=to_aware(data.get("valid_until")),
                weekdays=data.get("weekdays"),
                time_from=to_hhmm(data.get("time_from")),
                time_until=to_hhmm(data.get("time_until")),
                context=call.context,
            )
        except HomeAssistantError:
            raise
        except Exception as err:  # noqa: BLE001
            raise translate_error(err) from err

    async def update_code(call: ServiceCall) -> ServiceResponse:
        await _require_admin(hass, call)
        data = call.data
        manager = manager_for_code(hass, data["code_id"])
        changes: dict[str, Any] = {}
        for key in ("name", "code", "enabled", "weekdays"):
            if key in data:
                changes[key] = data[key]
        if data["clear_validity"]:
            changes["valid_from"] = None
            changes["valid_until"] = None
        for key in ("valid_from", "valid_until"):
            if key in data:
                changes[key] = to_aware(data[key])
        if data["clear_times"]:
            changes["time_from"] = None
            changes["time_until"] = None
        for key in ("time_from", "time_until"):
            if key in data:
                changes[key] = to_hhmm(data[key])
        try:
            return await manager.async_update(
                data["code_id"], context=call.context, **changes
            )
        except HomeAssistantError:
            raise
        except Exception as err:  # noqa: BLE001
            raise translate_error(err) from err

    async def delete_code(call: ServiceCall) -> ServiceResponse:
        await _require_admin(hass, call)
        manager = manager_for_code(hass, call.data["code_id"])
        try:
            return await manager.async_delete(call.data["code_id"], context=call.context)
        except HomeAssistantError:
            raise
        except Exception as err:  # noqa: BLE001
            raise translate_error(err) from err

    hass.services.async_register(
        DOMAIN, SERVICE_LIST, list_codes, LIST_SCHEMA, supports_response=SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_CREATE, create_code, CREATE_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(
        DOMAIN, SERVICE_UPDATE, update_code, UPDATE_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
    hass.services.async_register(
        DOMAIN, SERVICE_DELETE, delete_code, DELETE_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )

