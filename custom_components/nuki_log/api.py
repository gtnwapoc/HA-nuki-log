"""Schlanker Client für die Nuki Web API (https://api.nuki.io)."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import API_BASE_URL, LOG_FETCH_LIMIT

KEYPAD_CODE_TYPE = 13


class NukiError(Exception):
    """Allgemeiner Fehler der Nuki Web API."""


class NukiAuthError(NukiError):
    """Token ungültig oder ohne ausreichende Berechtigung (beim Lesen)."""


class NukiPermissionError(NukiError):
    """Token darf lesen, aber nicht schreiben (HTTP 403 bei Änderungen)."""


class NukiConnectionError(NukiError):
    """Nuki Web API nicht erreichbar."""


class NukiRequestError(NukiError):
    """Nuki hat die Änderung abgelehnt (HTTP 400/409/423 ...)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class NukiWebApi:
    """Zugriff auf Smartlocks, Aktivitätsprotokoll und Keypad-Codes."""

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self._session = session
        self._token = token

    async def _request(
        self,
        method: str,
        path: str,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> Any:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        writing = method != "GET"
        try:
            async with self._session.request(
                method,
                f"{API_BASE_URL}{path}",
                headers=headers,
                params=params,
                json=json,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status == 401 or (resp.status == 403 and not writing):
                    raise NukiAuthError(f"HTTP {resp.status} für {method} {path}")
                if resp.status == 403:
                    raise NukiPermissionError(
                        "Der Nuki-Token hat keine Berechtigung, Codes zu ändern"
                    )
                if resp.status == 429:
                    raise NukiError("Nuki Web API: zu viele Anfragen (HTTP 429)")
                if resp.status >= 400:
                    detail = (await resp.text())[:300]
                    raise NukiRequestError(
                        resp.status,
                        f"Nuki Web API: HTTP {resp.status} für {method} {path}: {detail}",
                    )
                if resp.status == 204:
                    return None
                text = await resp.text()
                if not text:
                    return None
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise NukiConnectionError(f"Nuki Web API nicht erreichbar: {err}") from err

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self._request("GET", path, params=params)

    # --- Lesen ------------------------------------------------------------

    async def get_smartlocks(self) -> list[dict[str, Any]]:
        """GET /smartlock – alle Geräte des Kontos."""
        data = await self._get("/smartlock")
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []

    async def get_log(
        self,
        smartlock_id: int,
        limit: int = LOG_FETCH_LIMIT,
        *,
        before_id: str | None = None,
        auth_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """GET /smartlock/{id}/log – neueste Einträge zuerst.

        before_id: nur Einträge, die älter sind als dieser Eintrag.
        auth_id: nur Einträge dieser Berechtigung.
        """
        params: dict[str, Any] = {"limit": min(limit, LOG_FETCH_LIMIT)}
        if before_id:
            params["id"] = before_id
        if auth_id:
            params["authId"] = auth_id
        data = await self._get(f"/smartlock/{smartlock_id}/log", params)
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []

    async def get_keypad_codes(self) -> list[dict[str, Any]]:
        """GET /smartlock/auth?types=13 – Keypad-Codes aller Schlösser."""
        data = await self._get("/smartlock/auth", {"types": str(KEYPAD_CODE_TYPE)})
        if not isinstance(data, list):
            return []
        return [
            d for d in data
            if isinstance(d, dict) and d.get("type") == KEYPAD_CODE_TYPE
        ]

    # --- Schreiben (Nuki führt alles asynchron aus, Antwort 204) -----------

    async def create_keypad_code(
        self, smartlock_ids: list[int], body: dict[str, Any]
    ) -> None:
        """PUT /smartlock/auth – Code auf einem oder mehreren Schlössern anlegen."""
        payload = {
            **body,
            "type": KEYPAD_CODE_TYPE,
            "smartlockIds": smartlock_ids,
            "remoteAllowed": False,
        }
        await self._request("PUT", "/smartlock/auth", json=payload)

    async def update_keypad_code(
        self, smartlock_id: int, auth_id: str, body: dict[str, Any]
    ) -> None:
        """POST /smartlock/{id}/auth/{authId} – Code ändern."""
        await self._request("POST", f"/smartlock/{smartlock_id}/auth/{auth_id}", json=body)

    async def delete_keypad_code(self, smartlock_id: int, auth_id: str) -> None:
        """DELETE /smartlock/{id}/auth/{authId} – Code löschen."""
        await self._request("DELETE", f"/smartlock/{smartlock_id}/auth/{auth_id}")
