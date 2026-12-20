"""Tests der Code-Verwaltung mit einer zustandsbehafteten Fake-Nuki-API."""

from unittest.mock import patch

import pytest

from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.nuki_log.api import NukiPermissionError
from custom_components.nuki_log.codes import NukiCodeManager
from custom_components.nuki_log.const import DOMAIN, EVENT_NUKI_CODE

API = "custom_components.nuki_log.api.NukiWebApi"
LOCKS = [{"smartlockId": 111, "accountId": 42, "name": "Haustür", "type": 4}]


class FakeNuki:
    def __init__(self):
        self.auths = [
            {"id": "c1", "smartlockId": 111, "type": 13, "name": "Florian", "code": 345987,
             "enabled": True, "allowedWeekDays": 127, "allowedFromTime": 0, "allowedUntilTime": 0},
        ]
        self.calls = []
        self.next_id = 2

    async def get_smartlocks(self, *_):
        return LOCKS

    log: list = []
    log_calls: list = []

    async def get_log(self, _sid, limit=50, before_id=None, auth_id=None):
        self.log_calls.append((before_id, auth_id))
        items = self.log
        if before_id:
            idx = next(i for i, e in enumerate(items) if e["id"] == before_id)
            items = items[idx + 1:]
        if auth_id:
            items = [e for e in items if e.get("authId") == auth_id]
        return [dict(e) for e in items[:limit]]

    async def get_keypad_codes(self, *_):
        return [dict(a) for a in self.auths]

    async def create_keypad_code(self, _self, ids, body):
        self.calls.append(("create", ids, body))
        for sid in ids:
            self.auths.append({"id": f"c{self.next_id}", "smartlockId": sid, "type": 13, "enabled": True, **body})
            self.next_id += 1

    async def update_keypad_code(self, _self, sid, auth_id, body):
        self.calls.append(("update", sid, auth_id, body))
        for a in self.auths:
            if a["id"] == auth_id:
                a.update(body)

    async def delete_keypad_code(self, _self, sid, auth_id):
        self.calls.append(("delete", sid, auth_id))
        self.auths = [a for a in self.auths if a["id"] != auth_id]


@pytest.fixture
def fake():
    return FakeNuki()


@pytest.fixture
async def setup(hass: HomeAssistant, fake):
    hass.config.language = "de"
    await hass.config.async_set_time_zone("Europe/Berlin")
    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"}, unique_id="42",
                            options={"manage_codes": True})
    entry.add_to_hass(hass)
    patches = [
        patch(f"{API}.get_smartlocks", fake.get_smartlocks),
        patch(f"{API}.get_log", fake.get_log),
        patch(f"{API}.get_keypad_codes", fake.get_keypad_codes),
        patch(f"{API}.create_keypad_code", lambda s, i, b: fake.create_keypad_code(s, i, b)),
        patch(f"{API}.update_keypad_code", lambda s, sid, a, b: fake.update_keypad_code(s, sid, a, b)),
        patch(f"{API}.delete_keypad_code", lambda s, sid, a: fake.delete_keypad_code(s, sid, a)),
        patch.object(NukiCodeManager, "poll_interval", 0),
    ]
    for p in patches:
        p.start()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    for p in patches:
        p.stop()


async def test_list_and_create(hass, setup, fake, hass_admin_user):
    ctx = Context(user_id=hass_admin_user.id)
    res = await hass.services.async_call(DOMAIN, "list_keypad_codes", {}, blocking=True,
                                         return_response=True, context=ctx)
    assert res["codes"][0]["name"] == "Florian" and res["codes"][0]["code"] == "345987"
    assert res["codes"][0]["lock_name"] == "Haustür"

    events = []
    hass.bus.async_listen(EVENT_NUKI_CODE, events.append)
    res = await hass.services.async_call(
        DOMAIN, "create_keypad_code",
        {"name": "Gast Samstag", "weekdays": ["sat"], "time_from": "14:00", "time_until": "18:00",
         "valid_until": "2026-12-31 23:00:00"},
        blocking=True, return_response=True, context=ctx,
    )
    await hass.async_block_till_done()
    assert res["confirmed"] is True and len(res["code"]) == 6 and res["smartlock_ids"] == [111]
    _, ids, body = fake.calls[-1]
    assert ids == [111] and body["allowedWeekDays"] == 2 and body["allowedFromTime"] == 840
    assert body["allowedUntilDate"] == "2026-12-31T22:00:00.000Z"  # 23:00 Europe/Berlin
    assert events[0].data["message"].startswith("Code „Gast Samstag“ angelegt")


async def test_duplicate_code_rejected(hass, setup, fake):
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "create_keypad_code",
                                       {"name": "Doppelt", "code": "345987"}, blocking=True)
    assert not fake.calls


async def test_update_and_delete(hass, setup, fake):
    res = await hass.services.async_call(DOMAIN, "update_keypad_code",
                                         {"code_id": "c1", "enabled": False, "name": "Florian A."},
                                         blocking=True, return_response=True)
    assert res["confirmed"] is True
    _, sid, auth_id, body = fake.calls[-1]
    assert (sid, auth_id) == (111, "c1")
    assert body["enabled"] is False and body["code"] == 345987 and body["name"] == "Florian A."
    assert body["allowedUntilDate"] is None

    res = await hass.services.async_call(DOMAIN, "delete_keypad_code", {"code_id": "c1"},
                                         blocking=True, return_response=True)
    assert res["confirmed"] is True and fake.auths == []


async def test_non_admin_rejected(hass, setup, hass_read_only_user):
    with pytest.raises(Unauthorized):
        await hass.services.async_call(DOMAIN, "delete_keypad_code", {"code_id": "c1"}, blocking=True,
                                       context=Context(user_id=hass_read_only_user.id))


async def test_permission_error_message(hass, setup):
    async def deny(*_a, **_k):
        raise NukiPermissionError("403")

    with patch(f"{API}.delete_keypad_code", deny), pytest.raises(Exception) as err:
        await hass.services.async_call(DOMAIN, "delete_keypad_code", {"code_id": "c1"}, blocking=True)
    assert "keine Codes ändern" in str(err.value)


async def test_websocket(hass, setup, fake, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "nuki_log/codes/list"})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["enabled"] is True
    assert msg["result"]["locks"] == [{"id": 111, "name": "Haustür"}]

    await client.send_json({"id": 2, "type": "nuki_log/codes/create", "name": "Neu", "code": "456789",
                            "smartlock_ids": [111], "valid_from": None, "weekdays": ["mon", "tue"]})
    msg = await client.receive_json()
    assert msg["success"] and msg["result"]["code"] == "456789"

    await client.send_json({"id": 3, "type": "nuki_log/codes/create", "name": "Falsch", "code": "120000"})
    msg = await client.receive_json()
    assert not msg["success"] and "0" in msg["error"]["message"]

    await client.send_json({"id": 4, "type": "nuki_log/codes/update", "code_id": "c1",
                            "valid_until": "2027-01-31T23:00:00.000Z"})
    msg = await client.receive_json()
    assert msg["success"]
    assert fake.calls[-1][3]["allowedUntilDate"] == "2027-01-31T23:00:00.000Z"


async def test_manage_disabled_has_no_codes(hass, fake):
    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"})
    entry.add_to_hass(hass)
    with patch(f"{API}.get_smartlocks", fake.get_smartlocks), patch(f"{API}.get_log", fake.get_log):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.runtime_data.manager is None
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "list_keypad_codes", {}, blocking=True, return_response=True)


async def test_codes_read_denied_keeps_log_running(hass, fake):
    from custom_components.nuki_log.api import NukiAuthError

    async def deny(*_a, **_k):
        raise NukiAuthError("403")

    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"}, options={"manage_codes": True})
    entry.add_to_hass(hass)
    with patch(f"{API}.get_smartlocks", fake.get_smartlocks), patch(f"{API}.get_log", fake.get_log), \
         patch(f"{API}.get_keypad_codes", deny):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.state.value == "loaded"
        assert not any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())
        with pytest.raises(Exception) as err:
            await hass.services.async_call(DOMAIN, "list_keypad_codes", {}, blocking=True, return_response=True)
        assert "nicht lesen" in str(err.value)


def _log_entry(i: int, auth: str) -> dict:
    from datetime import datetime, timedelta, timezone
    date = datetime(2026, 12, 20, 12, tzinfo=timezone.utc) - timedelta(minutes=i)
    return {"id": f"l{i:03d}", "smartlockId": 111, "authId": auth, "name": "Anna" if auth == "a1" else "Bob",
            "action": 1, "trigger": 255, "state": 0 if i % 7 else 224, "source": 1,
            "date": date.strftime("%Y-%m-%dT%H:%M:%S.000Z")}


async def test_websocket_log(hass, fake, hass_ws_client):
    fake.log = [_log_entry(i, "a1" if i % 2 else "b2") for i in range(70)]
    fake.log_calls = []
    entry = MockConfigEntry(domain=DOMAIN, data={"api_token": "tok"}, options={"manage_codes": True})
    entry.add_to_hass(hass)
    with patch(f"{API}.get_smartlocks", fake.get_smartlocks), patch(f"{API}.get_log", fake.get_log), \
         patch(f"{API}.get_keypad_codes", fake.get_keypad_codes):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        client = await hass_ws_client(hass)
        calls_before = len(fake.log_calls)

        # Ohne Filter: aus dem Cache des Coordinators, kein neuer API-Aufruf
        await client.send_json_auto_id({"type": "nuki_log/log/list"})
        res = (await client.receive_json())["result"]
        assert len(fake.log_calls) == calls_before
        assert len(res["entries"]) == 50 and res["more"] == {"111": True}
        first = res["entries"][0]
        assert first["id"] == "l000" and first["lock_name"] and first["message"]
        assert any(not e["success"] for e in res["entries"])

        # Ältere Einträge
        await client.send_json_auto_id({"type": "nuki_log/log/list", "before": {"111": res["entries"][-1]["id"]}})
        older = (await client.receive_json())["result"]
        assert [e["id"] for e in older["entries"]][:1] == ["l050"] and len(older["entries"]) == 20
        assert older["more"] == {"111": False}

        # Nur ein Code
        await client.send_json_auto_id({"type": "nuki_log/log/list", "auth_id": "a1"})
        only = (await client.receive_json())["result"]
        assert only["entries"] and all(e["auth_id"] == "a1" for e in only["entries"])


async def test_websocket_log_admin_only(hass, setup, hass_ws_client, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": "nuki_log/log/list"})
    msg = await client.receive_json()
    assert not msg["success"] and msg["error"]["code"] == "unauthorized"
