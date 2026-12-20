"""Einrichtungs- und Optionsdialog."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import NukiAuthError, NukiError, NukiWebApi
from .const import (
    CONF_API_TOKEN,
    CONF_HISTORY_SIZE,
    CONF_MANAGE_CODES,
    CONF_SCAN_INTERVAL,
    DEFAULT_HISTORY_SIZE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    LOGGER,
    MAX_HISTORY_SIZE,
    MAX_SCAN_INTERVAL,
    MIN_HISTORY_SIZE,
    MIN_SCAN_INTERVAL,
)

TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_API_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


async def _validate_token(hass: HomeAssistant, token: str) -> list[dict[str, Any]]:
    """Token prüfen: Geräteliste und Protokoll des ersten Geräts lesen."""
    api = NukiWebApi(async_get_clientsession(hass), token)
    locks = await api.get_smartlocks()
    if locks:
        # Prüft zugleich die Berechtigung "Aktivitätsprotokoll anzeigen".
        await api.get_log(locks[0]["smartlockId"], 1)
    return locks


class NukiLogConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichtung über die Oberfläche."""

    VERSION = 1

    async def _async_check(
        self, user_input: dict[str, Any], errors: dict[str, str]
    ) -> list[dict[str, Any]] | None:
        try:
            locks = await _validate_token(self.hass, user_input[CONF_API_TOKEN].strip())
        except NukiAuthError:
            errors["base"] = "invalid_auth"
        except NukiError:
            errors["base"] = "cannot_connect"
        except Exception:  # noqa: BLE001
            LOGGER.exception("Unerwarteter Fehler beim Prüfen des Nuki-Tokens")
            errors["base"] = "unknown"
        else:
            if not locks:
                errors["base"] = "no_devices"
            else:
                return locks
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            locks = await self._async_check(user_input, errors)
            if locks is not None:
                account_id = locks[0].get("accountId")
                if account_id is not None:
                    await self.async_set_unique_id(str(account_id))
                    self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Nuki Protokoll",
                    data={CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip()},
                )
        return self.async_show_form(
            step_id="user", data_schema=TOKEN_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            locks = await self._async_check(user_input, errors)
            if locks is not None:
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(),
                    data_updates={CONF_API_TOKEN: user_input[CONF_API_TOKEN].strip()},
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=TOKEN_SCHEMA, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NukiLogOptionsFlow()


class NukiLogOptionsFlow(OptionsFlow):
    """Abfrageintervall und Anzahl angezeigter Einträge."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            data = {k: int(v) for k, v in user_input.items() if k != CONF_MANAGE_CODES}
            data[CONF_MANAGE_CODES] = bool(user_input.get(CONF_MANAGE_CODES, False))
            return self.async_create_entry(data=data)
        options = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        unit_of_measurement="s",
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_HISTORY_SIZE,
                    default=options.get(CONF_HISTORY_SIZE, DEFAULT_HISTORY_SIZE),
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_HISTORY_SIZE,
                        max=MAX_HISTORY_SIZE,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
                vol.Required(
                    CONF_MANAGE_CODES,
                    default=options.get(CONF_MANAGE_CODES, False),
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
