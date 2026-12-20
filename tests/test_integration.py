from unittest.mock import AsyncMock, patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuki_log.api import NukiAuthError
from custom_components.nuki_log.const import DOMAIN, EVENT_NUKI_LOG

LOCKS = [{"smartlockId": 111, "accountId": 42, "name": "Haustür", "type": 4}]

LOG_1 = [
    {"id": "a2", "smartlockId": 111, "deviceType": 4, "name": "",
     "action": 2, "trigger": 6, "state": 0, "date": "2026-12-20T07:00:00.000Z"},
    {"id": "a1", "smartlockId": 111, "deviceType": 4, "name": "Max", "authId": "x",
     "action": 1, "trigger": 5, "state": 0, "date": "2026-12-20T06:00:00.000Z"},
]
NEW = [
    {"id": "a4", "smartlockId": 111, "deviceType": 4, "name": "Gast",
     "action": 1, "trigger": 255, "state": 224, "source": 1, "date": "2026-12-20T08:05:00.000Z"},
    {"id": "a3", "smartlockId": 111, "deviceType": 4, "name": "Anna",
     "action": 3, "trigger": 5, "state": 0, "date": "2026-12-20T08:00:00.000Z"},
]

API = "custom_components.nuki_log.api.NukiWebApi"


async def test_config_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    with patch(f"{API}.get_smartlocks", AsyncMock(side_effect=NukiAuthError("401"))):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"api_token": "bad"}
        )
    assert result["errors"] == {"base": "invalid_auth"}

    with patch(f"{API}.get_smartlocks", AsyncMock(return_value=LOCKS)), patch(
        f"{API}.get_log", AsyncMock(return_value=LOG_1)
    ), patch("custom_components.nuki_log.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"api_token": " tok "}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"api_token": "tok"}
    assert result["result"].unique_id == "42"


async def test_options_flow(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"})
    entry.add_to_hass(hass)
    with patch(f"{API}.get_smartlocks", AsyncMock(return_value=LOCKS)), patch(
        f"{API}.get_log", AsyncMock(return_value=LOG_1)
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        result = await hass.config_entries.options.async_init(entry.entry_id)
        assert result["type"] is FlowResultType.FORM
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"scan_interval": 120, "history_size": 10}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"scan_interval": 120, "history_size": 10, "manage_codes": False}


async def test_entities_and_events(hass: HomeAssistant) -> None:
    hass.config.language = "de"
    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"}, unique_id="42")
    entry.add_to_hass(hass)

    get_log = AsyncMock(return_value=LOG_1)
    with patch(f"{API}.get_smartlocks", AsyncMock(return_value=LOCKS)), patch(
        f"{API}.get_log", get_log
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        ent_reg = er.async_get(hass)
        ids = {
            e.translation_key: e.entity_id
            for e in er.async_entries_for_config_entry(ent_reg, entry.entry_id)
        }
        print(ids)
        last = hass.states.get(ids["last_activity"])
        assert last.state == "Zugesperrt – Auto-Lock"
        assert len(last.attributes["entries"]) == 2
        assert hass.states.get(ids["last_user"]).state == "Max"
        assert hass.states.get(ids["last_activity_time"]).state == "2026-12-20T07:00:00+00:00"
        ev_state = hass.states.get(ids["activity"])
        assert ev_state.state == "unknown"  # keine Events für Altbestand

        events = []
        hass.bus.async_listen(EVENT_NUKI_LOG, lambda e: events.append(e))

        get_log.return_value = NEW + LOG_1
        await entry.runtime_data.log.async_refresh()
        await hass.async_block_till_done()

    assert [e.data["message"] for e in events] == [
        "Geöffnet (Falle gezogen) – Anna (App)",
        "Fehlversuch – Gast (Keypad): Ungültiger Code",
    ]
    ev_state = hass.states.get(ids["activity"])
    assert ev_state.attributes["event_type"] == "unlock"
    assert ev_state.attributes["user"] == "Gast"
    assert hass.states.get(ids["last_user"]).state == "Gast"

    # Logbuch-Beschreibung
    from custom_components.nuki_log import logbook as nl

    described = {}
    nl.async_describe_events(hass, lambda d, ev, fn: described.setdefault(ev, fn))
    out = described[EVENT_NUKI_LOG](events[0])
    assert out == {"name": "Haustür", "message": "Geöffnet (Falle gezogen) – Anna (App)"}

    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_auth_failure_starts_reauth(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"})
    entry.add_to_hass(hass)
    with patch(f"{API}.get_smartlocks", AsyncMock(side_effect=NukiAuthError("401"))):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)
