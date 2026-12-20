"""Schlanker Client für die Nuki Web API (https://api.nuki.io)."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import API_BASE_URL, LOG_FETCH_LIMIT


class NukiError(Exception):
    """Allgemeiner Fehler der Nuki Web API."""


class NukiAuthError(NukiError):
    """Token ungültig oder ohne ausreichende Berechtigung."""


class NukiConnectionError(NukiError):
    """Nuki Web API nicht erreichbar."""


class NukiWebApi:
    """Liest Smartlocks und Aktivitätsprotokoll über die Nuki Web API."""

    def __init__(self, session: aiohttp.ClientSession, token: str) -> None:
        self._session = session
        self._token = token

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Accept": "application/json",
        }
        try:
            async with self._session.get(
                f"{API_BASE_URL}{path}",
                headers=headers,
                params=params,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as resp:
                if resp.status in (401, 403):
                    raise NukiAuthError(f"HTTP {resp.status} für {path}")
                if resp.status == 429:
                    raise NukiError("Nuki Web API: zu viele Anfragen (HTTP 429)")
                if resp.status >= 400:
                    raise NukiError(f"Nuki Web API: HTTP {resp.status} für {path}")
                return await resp.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError) as err:
            raise NukiConnectionError(f"Nuki Web API nicht erreichbar: {err}") from err

    async def get_smartlocks(self) -> list[dict[str, Any]]:
        """GET /smartlock – alle Geräte des Kontos."""
        data = await self._get("/smartlock")
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []

    async def get_log(
        self, smartlock_id: int, limit: int = LOG_FETCH_LIMIT
    ) -> list[dict[str, Any]]:
        """GET /smartlock/{id}/log – neueste Einträge zuerst."""
        data = await self._get(
            f"/smartlock/{smartlock_id}/log", {"limit": min(limit, LOG_FETCH_LIMIT)}
        )
        return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []
