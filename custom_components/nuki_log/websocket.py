"""WebSocket-Befehle für die Seite „Nuki Codes“ (nur für Admins)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback

from .helpers import (
    managers,
    manager_for_code,
    manager_for_locks,
    to_aware,
    to_hhmm,
    translate_error,
)
from .keypad import WEEKDAYS

_NULLABLE_STR = vol.Any(None, str)
_WEEKDAYS = [vol.In(WEEKDAYS)]


def _fields(required_name: bool) -> dict:
    name_key = vol.Required("name") if required_name else vol.Optional("name")
    return {
        name_key: str,
        vol.Optional("code"): _NULLABLE_STR,
        vol.Optional("valid_from"): _NULLABLE_STR,
        vol.Optional("valid_until"): _NULLABLE_STR,
        vol.Optional("weekdays"): _WEEKDAYS,
        vol.Optional("time_from"): _NULLABLE_STR,
        vol.Optional("time_until"): _NULLABLE_STR,
    }


async def _run(connection: websocket_api.ActiveConnection, msg: dict, coro) -> None:
    try:
        result = await coro
    except Exception as err:  # noqa: BLE001
        error = translate_error(err)
        connection.send_error(msg["id"], "nuki_error", str(error))
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): "nuki_log/codes/list"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_list(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    async def run() -> dict[str, Any]:
        found = managers(hass)
        if not found:
            return {"enabled": False, "locks": [], "codes": []}
        locks: list[dict] = []
        codes: list[dict] = []
        for manager in found:
            locks += [{"id": sid, "name": name} for sid, name in manager.locks.items()]
            for c in await manager.async_list():
                codes.append({**c.as_dict(), "lock_name": manager.lock_name(c.smartlock_id)})
        return {"enabled": True, "locks": locks, "codes": codes}

    await _run(connection, msg, run())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "nuki_log/codes/generate",
        vol.Optional("smartlock_ids"): [int],
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_generate(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    async def run() -> dict[str, Any]:
        manager = manager_for_locks(hass, msg.get("smartlock_ids"))
        return {"code": await manager.async_generate_code(msg.get("smartlock_ids"))}

    await _run(connection, msg, run())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "nuki_log/codes/create",
        vol.Optional("smartlock_ids"): [int],
        **_fields(required_name=True),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_create(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    async def run() -> dict[str, Any]:
        manager = manager_for_locks(hass, msg.get("smartlock_ids"))
        return await manager.async_create(
            name=msg["name"],
            code=msg.get("code") or None,
            smartlock_ids=msg.get("smartlock_ids"),
            valid_from=to_aware(msg.get("valid_from")),
            valid_until=to_aware(msg.get("valid_until")),
            weekdays=msg.get("weekdays"),
            time_from=to_hhmm(msg.get("time_from")),
            time_until=to_hhmm(msg.get("time_until")),
            context=connection.context(msg),
        )

    await _run(connection, msg, run())


@websocket_api.websocket_command(
    {
        vol.Required("type"): "nuki_log/codes/update",
        vol.Required("code_id"): str,
        vol.Optional("enabled"): bool,
        **_fields(required_name=False),
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_update(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    async def run() -> dict[str, Any]:
        manager = manager_for_code(hass, msg["code_id"])
        changes: dict[str, Any] = {}
        for key in ("name", "code", "enabled", "weekdays"):
            if key in msg:
                changes[key] = msg[key]
        for key in ("valid_from", "valid_until"):
            if key in msg:
                changes[key] = to_aware(msg[key])
        for key in ("time_from", "time_until"):
            if key in msg:
                changes[key] = to_hhmm(msg[key])
        return await manager.async_update(
            msg["code_id"], context=connection.context(msg), **changes
        )

    await _run(connection, msg, run())


@websocket_api.websocket_command(
    {vol.Required("type"): "nuki_log/codes/delete", vol.Required("code_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict) -> None:
    async def run() -> dict[str, Any]:
        manager = manager_for_code(hass, msg["code_id"])
        return await manager.async_delete(msg["code_id"], context=connection.context(msg))

    await _run(connection, msg, run())


@callback
def async_register_websocket(hass: HomeAssistant) -> None:
    for handler in (ws_list, ws_generate, ws_create, ws_update, ws_delete):
        websocket_api.async_register_command(hass, handler)

