from datetime import datetime, timedelta, timezone

import pytest

from custom_components.nuki_log.keypad import (
    CodeValidationError,
    KeypadCode,
    build_body,
    generate_code,
    mask_to_weekdays,
    validate_code,
    weekdays_to_mask,
)


@pytest.mark.parametrize(
    ("code", "key"),
    [("12345", "code_format"), ("1234567", "code_format"), ("12a456", "code_format"),
     ("345078", "code_zero"), ("123456", "code_prefix"), ("129876", "code_prefix")],
)
def test_validate_code_rejects(code, key):
    with pytest.raises(CodeValidationError) as err:
        validate_code(code)
    assert err.value.key == key


def test_validate_code_accepts():
    assert validate_code(345987) == "345987"
    assert validate_code(" 213456 ") == "213456"


def test_generate_code_rules_and_uniqueness():
    taken = {generate_code() for _ in range(50)}
    for _ in range(200):
        code = generate_code(taken)
        assert validate_code(code) == code
        assert code not in taken
        assert len(set(code)) > 1


def test_weekday_mask_roundtrip():
    assert weekdays_to_mask(None) == 127
    assert weekdays_to_mask(["mon"]) == 64
    assert weekdays_to_mask(["sat", "sun"]) == 3
    assert mask_to_weekdays(64 + 4) == ["mon", "fri"]
    assert mask_to_weekdays(0) == ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    with pytest.raises(CodeValidationError):
        weekdays_to_mask([])


def test_build_body_create_and_update():
    start = datetime(2026, 12, 24, 14, 0, tzinfo=timezone(timedelta(hours=1)))
    body = build_body(name="Gast", code="345987", valid_from=start, weekdays=["mon", "fri"],
                      time_from="08:00", time_until="18:30")
    assert body == {
        "name": "Gast", "code": 345987, "allowedWeekDays": 68,
        "allowedFromTime": 480, "allowedUntilTime": 1110,
        "allowedFromDate": "2026-12-24T13:00:00.000Z",
    }
    upd = build_body(name="Gast", code="345987", enabled=False, for_update=True)
    assert upd["enabled"] is False
    assert upd["allowedFromDate"] is None and upd["allowedUntilDate"] is None
    assert upd["allowedFromTime"] == 0 and upd["allowedWeekDays"] == 127


def test_build_body_rejects_bad_input():
    now = datetime.now(timezone.utc)
    with pytest.raises(CodeValidationError):
        build_body(name="x" * 33, code="345987")
    with pytest.raises(CodeValidationError):
        build_body(name="Gast", code="345987", valid_from=now, valid_until=now)
    with pytest.raises(CodeValidationError):
        build_body(name="Gast", code="345987", time_from="18:00", time_until="08:00")


def test_keypad_code_from_api_and_status():
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    raw = {"id": "a", "smartlockId": 1, "type": 13, "name": "Gast", "code": 345987,
           "enabled": True, "allowedUntilDate": "2026-12-19T00:00:00.000Z",
           "allowedWeekDays": 96, "allowedFromTime": 0, "allowedUntilTime": 0}
    code = KeypadCode.from_api(raw)
    assert code.code == "345987"
    assert code.weekdays == ["mon", "tue"]
    assert code.time_from is None
    assert code.status(now) == "expired"
    assert KeypadCode.from_api({**raw, "allowedUntilDate": None}).status(now) == "active"
    assert KeypadCode.from_api({**raw, "enabled": False}).status(now) == "disabled"
    assert "code" not in code.as_dict(include_code=False)
