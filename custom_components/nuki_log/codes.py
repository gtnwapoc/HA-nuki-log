"""Verwaltung der Keypad-Codes: Abruf, Anlegen, Ändern, Löschen."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Callable, Optional

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import NukiAuthError, NukiError, NukiWebApi
from .const import CODES_SCAN_INTERVAL, DOMAIN, EVENT_NUKI_CODE, LOGGER
from .keypad import CodeValidationError, KeypadCode, build_body, generate_code, validate_code

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry

    from .coordinator import NukiLogCoordinator

# Platzhalter für "Feld nicht ändern" bei update().
UNSET: Any = object()


class NukiCodesCoordinator(DataUpdateCoordinator[list[KeypadCode]]):
    """Lädt die Keypad-Codes aller Schlösser."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, api: NukiWebApi) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_codes",
            update_interval=timedelta(seconds=CODES_SCAN_INTERVAL),
        )
        self.api = api

    async def _async_update_data(self) -> list[KeypadCode]:
        try:
            raw = await self.api.get_keypad_codes()
        except NukiAuthError as err:
            # Kein Reauth: das Protokoll funktioniert mit dem Token weiterhin.
            raise UpdateFailed(
                "Der Nuki-Token darf die Keypad-Codes nicht lesen"
            ) from err
        except NukiError as err:
            raise UpdateFailed(str(err)) from err
        return _parse(raw)


def _parse(raw: list[dict]) -> list[KeypadCode]:
    codes = [KeypadCode.from_api(r) for r in raw]
    codes = [c for c in codes if c.id]
    codes.sort(key=lambda c: (c.name.lower(), c.smartlock_id))
    return codes


class NukiCodeManager:
    """Fachliche Operationen auf Keypad-Codes.

    Nuki führt Änderungen asynchron aus (HTTP 204). Danach wird die Liste
    erneut gelesen, bis die Änderung sichtbar ist (oder die Wartezeit endet).
    """

    poll_interval = 2.0
    poll_attempts = 8

    def __init__(
        self,
        hass: HomeAssistant,
        api: NukiWebApi,
        codes: NukiCodesCoordinator,
        log: NukiLogCoordinator,
    ) -> None:
        self.hass = hass
        self.api = api
        self.codes = codes
        self.log = log

    # --- Hilfen -----------------------------------------------------------

    @property
    def locks(self) -> dict[int, str]:
        return {sid: lock.name for sid, lock in (self.log.data or {}).items()}

    def lock_name(self, smartlock_id: int) -> str:
        return self.locks.get(smartlock_id, f"Nuki {smartlock_id}")

    def find(self, code_id: str) -> Optional[KeypadCode]:
        return next((c for c in self.codes.data or [] if c.id == code_id), None)

    async def _fetch(self) -> list[KeypadCode]:
        codes = _parse(await self.api.get_keypad_codes())
        self.codes.async_set_updated_data(codes)
        return codes

    async def _wait_for(
        self, check: Callable[[list[KeypadCode]], bool]
    ) -> tuple[bool, list[KeypadCode]]:
        codes: list[KeypadCode] = []
        for _ in range(self.poll_attempts):
            await asyncio.sleep(self.poll_interval)
            codes = await self._fetch()
            if check(codes):
                return True, codes
        return False, codes

    @staticmethod
    def _taken(codes: list[KeypadCode], smartlock_ids: list[int], skip_id: str = "") -> set[str]:
        return {c.code for c in codes if c.smartlock_id in smartlock_ids and c.id != skip_id}

    async def _fire(self, action: str, name: str, smartlock_id: int, context: Optional[Context]) -> None:
        user_name = None
        if context and context.user_id:
            user = await self.hass.auth.async_get_user(context.user_id)
            user_name = user.name if user else None
        german = (self.hass.config.language or "").startswith("de")
        verbs = (
            {"created": "angelegt", "updated": "geändert", "deleted": "gelöscht"}
            if german
            else {"created": "created", "updated": "updated", "deleted": "deleted"}
        )
        message = f"Code „{name}“ {verbs[action]}" if german else f"Code '{name}' {verbs[action]}"
        if user_name:
            message += f" ({'von' if german else 'by'} {user_name})"
        self.hass.bus.async_fire(
            EVENT_NUKI_CODE,
            {
                "action": action,
                "code_name": name,
                "smartlock_id": smartlock_id,
                "lock_name": self.lock_name(smartlock_id),
                "user_name": user_name,
                "message": message,
            },
            context=context,
        )

    # --- Operationen ------------------------------------------------------

    async def async_list(self, refresh: bool = True) -> list[KeypadCode]:
        if refresh:
            return await self._fetch()
        return list(self.codes.data or [])

    async def async_generate_code(self, smartlock_ids: Optional[list[int]] = None) -> str:
        codes = await self._fetch()
        ids = smartlock_ids or list(self.locks)
        return generate_code(self._taken(codes, ids))

    async def async_create(
        self,
        *,
        name: str,
        code: Optional[str] = None,
        smartlock_ids: Optional[list[int]] = None,
        valid_from: Optional[datetime] = None,
        valid_until: Optional[datetime] = None,
        weekdays: Optional[list[str]] = None,
        time_from: Optional[str] = None,
        time_until: Optional[str] = None,
        context: Optional[Context] = None,
    ) -> dict[str, Any]:
        locks = self.locks
        ids = [int(i) for i in smartlock_ids] if smartlock_ids else list(locks)
        unknown = [i for i in ids if i not in locks]
        if unknown or not ids:
            raise CodeValidationError("lock_unknown", f"Unbekanntes Schloss: {unknown or ids}")

        existing = await self._fetch()
        taken = self._taken(existing, ids)
        if code:
            code = validate_code(code)
            if code in taken:
                raise CodeValidationError(
                    "code_taken", "Dieser Code ist auf dem Schloss bereits vergeben."
                )
        else:
            code = generate_code(taken)

        body = build_body(
            name=name,
            code=code,
            valid_from=valid_from,
            valid_until=valid_until,
            weekdays=weekdays,
            time_from=time_from,
            time_until=time_until,
        )
        await self.api.create_keypad_code(ids, body)

        def created(codes: list[KeypadCode]) -> bool:
            found = {c.smartlock_id for c in codes if c.code == code and c.name == body["name"]}
            return all(i in found for i in ids)

        confirmed, codes = await self._wait_for(created)
        new = [c for c in codes if c.code == code and c.name == body["name"] and c.smartlock_id in ids]
        for sid in ids:
            await self._fire("created", body["name"], sid, context)
        return {
            "confirmed": confirmed,
            "code": code,
            "name": body["name"],
            "ids": [c.id for c in new],
            "smartlock_ids": ids,
        }

    async def async_update(
        self,
        code_id: str,
        *,
        name: Any = UNSET,
        code: Any = UNSET,
        enabled: Any = UNSET,
        valid_from: Any = UNSET,
        valid_until: Any = UNSET,
        weekdays: Any = UNSET,
        time_from: Any = UNSET,
        time_until: Any = UNSET,
        context: Optional[Context] = None,
    ) -> dict[str, Any]:
        codes = await self._fetch()
        current = next((c for c in codes if c.id == code_id), None)
        if current is None:
            raise CodeValidationError("code_not_found", "Code nicht gefunden.")

        def pick(value: Any, fallback: Any) -> Any:
            return fallback if value is UNSET else value

        new_code = pick(code, current.code)
        new_code = validate_code(new_code)
        if new_code != current.code and new_code in self._taken(
            codes, [current.smartlock_id], skip_id=current.id
        ):
            raise CodeValidationError(
                "code_taken", "Dieser Code ist auf dem Schloss bereits vergeben."
            )

        body = build_body(
            name=pick(name, current.name),
            code=new_code,
            enabled=bool(pick(enabled, current.enabled)),
            valid_from=pick(valid_from, current.allowed_from),
            valid_until=pick(valid_until, current.allowed_until),
            weekdays=pick(weekdays, current.weekdays),
            time_from=pick(time_from, current.time_from),
            time_until=pick(time_until, current.time_until),
            for_update=True,
        )
        await self.api.update_keypad_code(current.smartlock_id, current.id, body)

        def updated(items: list[KeypadCode]) -> bool:
            item = next((c for c in items if c.id == code_id), None)
            return (
                item is not None
                and not item.pending
                and item.name == body["name"]
                and item.code == new_code
                and item.enabled == body["enabled"]
            )

        confirmed, _ = await self._wait_for(updated)
        await self._fire("updated", body["name"], current.smartlock_id, context)
        return {"confirmed": confirmed, "id": code_id, "code": new_code, "name": body["name"]}

    async def async_delete(self, code_id: str, context: Optional[Context] = None) -> dict[str, Any]:
        codes = await self._fetch()
        current = next((c for c in codes if c.id == code_id), None)
        if current is None:
            raise CodeValidationError("code_not_found", "Code nicht gefunden.")
        await self.api.delete_keypad_code(current.smartlock_id, current.id)
        confirmed, _ = await self._wait_for(lambda items: all(c.id != code_id for c in items))
        await self._fire("deleted", current.name, current.smartlock_id, context)
        return {"confirmed": confirmed, "id": code_id, "name": current.name}
