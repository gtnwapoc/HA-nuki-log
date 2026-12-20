"""Keypad-Codes: Modell, Prüfregeln und Umrechnungen.

Ohne Home-Assistant-Imports, damit die Logik separat testbar ist.
Felder laut Swagger-Spec (SmartlockAuth / SmartlockAuthCreate / SmartlockAuthUpdate).
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from .log_entry import parse_nuki_date

MAX_NAME_LENGTH = 32  # Nuki-Limit für den Namen einer Berechtigung
CODE_LENGTH = 6

# Reihenfolge Mo..So, Bitmaske laut Nuki: 64 Mo, 32 Di, 16 Mi, 8 Do, 4 Fr, 2 Sa, 1 So
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKDAY_BITS = {day: 1 << (6 - i) for i, day in enumerate(WEEKDAYS)}
ALL_WEEKDAYS_MASK = 127

# Für zufällig erzeugte Codes zusätzlich vermeiden (wie im TSV-Plugin).
_WEAK_CODES = {"123456", "654321", "234567", "345678", "456789", "987654"}

STATUS_ACTIVE = "active"
STATUS_DISABLED = "disabled"
STATUS_EXPIRED = "expired"
STATUS_SCHEDULED = "scheduled"


class CodeValidationError(ValueError):
    """Eingabe verletzt eine Nuki-Regel. `key` ist ein Übersetzungsschlüssel."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key


# --- Code-Regeln ------------------------------------------------------------


def validate_code(code: Any) -> str:
    """Prüft einen Keypad-Code nach den Nuki-Regeln und gibt ihn als String zurück.

    6 Ziffern, keine 0, darf nicht mit "12" beginnen.
    """
    text = str(code).strip() if code is not None else ""
    if len(text) != CODE_LENGTH or not text.isdigit():
        raise CodeValidationError("code_format", "Der Code muss aus genau 6 Ziffern bestehen.")
    if "0" in text:
        raise CodeValidationError("code_zero", "Der Code darf keine 0 enthalten.")
    if text.startswith("12"):
        raise CodeValidationError("code_prefix", "Der Code darf nicht mit 12 beginnen.")
    return text


def generate_code(existing: Iterable[str] = ()) -> str:
    """Zufälligen gültigen Code erzeugen, der nicht in `existing` vorkommt."""
    taken = set(existing)
    for _ in range(500):
        code = "".join(secrets.choice("123456789") for _ in range(CODE_LENGTH))
        if code.startswith("12") or code in _WEAK_CODES or len(set(code)) == 1:
            continue
        if code not in taken:
            return code
    raise CodeValidationError("code_exhausted", "Es konnte kein freier Code erzeugt werden.")


def validate_name(name: Any) -> str:
    text = str(name or "").strip()
    if not text:
        raise CodeValidationError("name_missing", "Bitte einen Namen angeben.")
    if len(text) > MAX_NAME_LENGTH:
        raise CodeValidationError(
            "name_too_long", f"Der Name darf höchstens {MAX_NAME_LENGTH} Zeichen haben."
        )
    return text


# --- Umrechnungen -----------------------------------------------------------


def weekdays_to_mask(days: Optional[Iterable[str]]) -> int:
    if days is None:
        return ALL_WEEKDAYS_MASK
    mask = 0
    for day in days:
        if day not in WEEKDAY_BITS:
            raise CodeValidationError("weekday_invalid", f"Unbekannter Wochentag: {day}")
        mask |= WEEKDAY_BITS[day]
    if mask == 0:
        raise CodeValidationError("weekdays_empty", "Mindestens ein Wochentag muss erlaubt sein.")
    return mask


def mask_to_weekdays(mask: Any) -> list[str]:
    try:
        value = int(mask)
    except (TypeError, ValueError):
        value = ALL_WEEKDAYS_MASK
    if value <= 0:
        value = ALL_WEEKDAYS_MASK
    return [day for day in WEEKDAYS if value & WEEKDAY_BITS[day]]


def time_to_minutes(value: Optional[str]) -> int:
    """'HH:MM' (oder 'HH:MM:SS') -> Minuten seit Mitternacht."""
    if not value:
        return 0
    parts = str(value).split(":")
    try:
        hours, minutes = int(parts[0]), int(parts[1]) if len(parts) > 1 else 0
    except ValueError as err:
        raise CodeValidationError("time_invalid", f"Ungültige Uhrzeit: {value}") from err
    if not (0 <= hours < 24 and 0 <= minutes < 60):
        raise CodeValidationError("time_invalid", f"Ungültige Uhrzeit: {value}")
    return hours * 60 + minutes


def minutes_to_time(value: Any) -> Optional[str]:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return None
    if minutes <= 0:
        return None
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def format_nuki_date(value: Optional[datetime]) -> Optional[str]:
    """datetime (mit Zeitzone) -> '2026-12-20T08:00:00.000Z'."""
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError("datetime ohne Zeitzone")
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


# --- Modell -----------------------------------------------------------------


@dataclass
class KeypadCode:
    """Ein Keypad-Code (Berechtigung vom Typ 13) auf einem Schloss."""

    id: str
    smartlock_id: int
    name: str
    code: str
    enabled: bool
    allowed_from: Optional[datetime] = None
    allowed_until: Optional[datetime] = None
    weekdays: list[str] = field(default_factory=lambda: list(WEEKDAYS))
    time_from: Optional[str] = None
    time_until: Optional[str] = None
    last_active: Optional[datetime] = None
    created: Optional[datetime] = None
    pending: bool = False  # Nuki bearbeitet noch eine Änderung (operationId gesetzt)
    error: Optional[str] = None

    @classmethod
    def from_api(cls, raw: dict) -> "KeypadCode":
        code = raw.get("code")
        return cls(
            id=str(raw.get("id") or ""),
            smartlock_id=int(raw.get("smartlockId") or 0),
            name=str(raw.get("name") or ""),
            code=str(code) if code is not None else "",
            enabled=bool(raw.get("enabled", True)),
            allowed_from=parse_nuki_date(raw.get("allowedFromDate")),
            allowed_until=parse_nuki_date(raw.get("allowedUntilDate")),
            weekdays=mask_to_weekdays(raw.get("allowedWeekDays", ALL_WEEKDAYS_MASK)),
            time_from=minutes_to_time(raw.get("allowedFromTime")),
            time_until=minutes_to_time(raw.get("allowedUntilTime")),
            last_active=parse_nuki_date(raw.get("lastActiveDate")),
            created=parse_nuki_date(raw.get("creationDate")),
            pending=bool(raw.get("operationId")),
            error=raw.get("error") or None,
        )

    def status(self, now: Optional[datetime] = None) -> str:
        now = now or datetime.now(timezone.utc)
        if not self.enabled:
            return STATUS_DISABLED
        if self.allowed_until and self.allowed_until < now:
            return STATUS_EXPIRED
        if self.allowed_from and self.allowed_from > now:
            return STATUS_SCHEDULED
        return STATUS_ACTIVE

    def as_dict(self, include_code: bool = True, now: Optional[datetime] = None) -> dict:
        def iso(value: Optional[datetime]) -> Optional[str]:
            return value.isoformat() if value else None

        data = {
            "id": self.id,
            "smartlock_id": self.smartlock_id,
            "name": self.name,
            "enabled": self.enabled,
            "status": self.status(now),
            "valid_from": iso(self.allowed_from),
            "valid_until": iso(self.allowed_until),
            "weekdays": self.weekdays,
            "time_from": self.time_from,
            "time_until": self.time_until,
            "last_active": iso(self.last_active),
            "created": iso(self.created),
            "pending": self.pending,
            "error": self.error,
        }
        if include_code:
            data["code"] = self.code
        return data


def build_body(
    *,
    name: str,
    code: str,
    enabled: bool = True,
    valid_from: Optional[datetime] = None,
    valid_until: Optional[datetime] = None,
    weekdays: Optional[Iterable[str]] = None,
    time_from: Optional[str] = None,
    time_until: Optional[str] = None,
    for_update: bool = False,
) -> dict[str, Any]:
    """Request-Body für Anlegen (PUT) bzw. Ändern (POST) eines Keypad-Codes.

    Beim Ändern werden alle Felder gesendet; leere Datumsfelder als null,
    damit eine zuvor gesetzte Gültigkeit entfernt wird.
    """
    name = validate_name(name)
    code = validate_code(code)
    if valid_from and valid_until and valid_until <= valid_from:
        raise CodeValidationError("dates_order", "„Gültig bis“ muss nach „Gültig ab“ liegen.")
    from_minutes = time_to_minutes(time_from)
    until_minutes = time_to_minutes(time_until)
    if (from_minutes or until_minutes) and until_minutes <= from_minutes:
        raise CodeValidationError("times_order", "Die Endzeit muss nach der Startzeit liegen.")

    body: dict[str, Any] = {
        "name": name,
        "code": int(code),
        "allowedWeekDays": weekdays_to_mask(weekdays),
        "allowedFromTime": from_minutes,
        "allowedUntilTime": until_minutes,
    }
    from_str = format_nuki_date(valid_from)
    until_str = format_nuki_date(valid_until)
    if for_update:
        body["enabled"] = enabled
        body["remoteAllowed"] = False
        body["allowedFromDate"] = from_str
        body["allowedUntilDate"] = until_str
    else:
        if from_str:
            body["allowedFromDate"] = from_str
        if until_str:
            body["allowedUntilDate"] = until_str
    return body
