"""Auswertung einzelner Einträge aus GET /smartlock/{id}/log.

Bewusst ohne Home-Assistant-Imports, damit die Logik separat testbar ist.
Enum-Werte laut offizieller Swagger-Spec https://api.nuki.io/static/swagger/swagger.json
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

# deviceType: 0 Smart Lock 1.0/2.0, 2 Opener, 3 Smart Door, 4 Smart Lock 3.0/4.0, 5 Smart Lock Ultra
DEVICE_TYPE_OPENER = 2

DEVICE_MODELS = {
    0: "Smart Lock",
    2: "Opener",
    3: "Smart Door",
    4: "Smart Lock 3.0 / 4.0",
    5: "Smart Lock Ultra",
}

# Aktion -> stabiler Schlüssel (für Event-Typen und Automationen)
LOCK_ACTIONS = {
    1: "unlock",
    2: "lock",
    3: "unlatch",
    4: "lock_n_go",
    5: "lock_n_go_unlatch",
    208: "door_ajar",
    209: "door_status_mismatch",
    240: "door_opened",
    241: "door_closed",
    242: "door_sensor_jammed",
    243: "firmware_update",
    250: "door_log_enabled",
    251: "door_log_disabled",
    252: "initialization",
    253: "calibration",
    254: "log_enabled",
    255: "log_disabled",
}

OPENER_ACTIONS = {
    1: "rto_activated",
    2: "rto_deactivated",
    3: "electric_strike",
    4: "continuous_mode_activated",
    5: "continuous_mode_deactivated",
    224: "doorbell",
}

ACTION_OTHER = "other"

EVENT_TYPES = sorted(
    set(LOCK_ACTIONS.values()) | set(OPENER_ACTIONS.values()) | {ACTION_OTHER}
)

ACTION_LABELS = {
    "de": {
        "unlock": "Aufgesperrt",
        "lock": "Zugesperrt",
        "unlatch": "Geöffnet (Falle gezogen)",
        "lock_n_go": "Lock 'n' Go",
        "lock_n_go_unlatch": "Lock 'n' Go mit Öffnen",
        "door_ajar": "Warnung: Tür angelehnt",
        "door_status_mismatch": "Warnung: Türstatus abweichend",
        "door_opened": "Tür geöffnet",
        "door_closed": "Tür geschlossen",
        "door_sensor_jammed": "Türsensor blockiert",
        "firmware_update": "Firmware-Update",
        "door_log_enabled": "Tür-Protokoll aktiviert",
        "door_log_disabled": "Tür-Protokoll deaktiviert",
        "initialization": "Initialisierung",
        "calibration": "Kalibrierung",
        "log_enabled": "Protokoll aktiviert",
        "log_disabled": "Protokoll deaktiviert",
        "rto_activated": "Ring to Open aktiviert",
        "rto_deactivated": "Ring to Open deaktiviert",
        "electric_strike": "Türsummer betätigt",
        "continuous_mode_activated": "Dauermodus aktiviert",
        "continuous_mode_deactivated": "Dauermodus deaktiviert",
        "doorbell": "Klingel erkannt",
        "other": "Aktion {code}",
    },
    "en": {
        "unlock": "Unlocked",
        "lock": "Locked",
        "unlatch": "Unlatched",
        "lock_n_go": "Lock 'n' Go",
        "lock_n_go_unlatch": "Lock 'n' Go with unlatch",
        "door_ajar": "Warning: door ajar",
        "door_status_mismatch": "Warning: door status mismatch",
        "door_opened": "Door opened",
        "door_closed": "Door closed",
        "door_sensor_jammed": "Door sensor jammed",
        "firmware_update": "Firmware update",
        "door_log_enabled": "Door log enabled",
        "door_log_disabled": "Door log disabled",
        "initialization": "Initialization",
        "calibration": "Calibration",
        "log_enabled": "Log enabled",
        "log_disabled": "Log disabled",
        "rto_activated": "Ring to Open activated",
        "rto_deactivated": "Ring to Open deactivated",
        "electric_strike": "Electric strike actuated",
        "continuous_mode_activated": "Continuous mode activated",
        "continuous_mode_deactivated": "Continuous mode deactivated",
        "doorbell": "Doorbell recognized",
        "other": "Action {code}",
    },
}

TRIGGER_LABELS = {
    "de": {
        0: "System",
        1: "Manuell",
        2: "Taste am Gerät",
        3: "Automatisch",
        4: "Web",
        5: "App",
        6: "Auto-Lock",
        7: "Zubehör",
        253: "Keypad (Fehler)",
        255: "Keypad",
    },
    "en": {
        0: "System",
        1: "Manual",
        2: "Button",
        3: "Automatic",
        4: "Web",
        5: "App",
        6: "Auto lock",
        7: "Accessory",
        253: "Keypad (error)",
        255: "Keypad",
    },
}

SOURCE_LABELS = {
    "de": {0: "Standard", 1: "Keypad-Code", 2: "Fingerabdruck", 3: "Tap to Unlock"},
    "en": {0: "Default", 1: "Keypad code", 2: "Fingerprint", 3: "Tap to unlock"},
}

# state im Log-Eintrag = Abschluss-Code des Vorgangs (0 = Erfolg).
# Achtung: NICHT dasselbe wie state.state eines Smartlock-Objekts.
STATE_LABELS = {
    "de": {
        0: "Erfolgreich",
        1: "Motor blockiert",
        2: "Abgebrochen",
        3: "Zu kürzlich",
        4: "Beschäftigt",
        5: "Motorspannung zu niedrig",
        6: "Fehler Kupplung",
        7: "Motor-Stromfehler",
        8: "Unvollständig",
        9: "Abgelehnt",
        10: "Abgelehnt (Nachtmodus)",
        224: "Ungültiger Code",
        225: "Ungültiger Fingerabdruck",
        226: "Ungültiger NFC-Tag",
        254: "Sonstiger Fehler",
        255: "Unbekannter Fehler",
    },
    "en": {
        0: "Success",
        1: "Motor blocked",
        2: "Canceled",
        3: "Too recent",
        4: "Busy",
        5: "Low motor voltage",
        6: "Clutch failure",
        7: "Motor power failure",
        8: "Incomplete",
        9: "Rejected",
        10: "Rejected (night mode)",
        224: "Invalid code",
        225: "Invalid fingerprint",
        226: "Invalid NFC tag",
        254: "Other error",
        255: "Unknown error",
    },
}

# Wer war es, wenn die API keinen Namen liefert?
UNKNOWN_USER = {"de": "Unbekannt", "en": "Unknown"}


def _lang(language: Optional[str]) -> str:
    return "de" if (language or "").lower().startswith("de") else "en"


def _int(value: Any, default: int = -1) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def parse_nuki_date(value: Any) -> Optional[datetime]:
    """Wandelt '2026-12-20T08:15:30.000Z' in ein UTC-datetime um."""
    if not isinstance(value, str) or not value:
        return None
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        # Ältere Pythons verlangen 3 oder 6 Nachkommastellen: Bruchteil weglassen.
        main, _, rest = text.partition(".")
        offset = ""
        for sep in ("+", "-"):
            if sep in rest:
                offset = sep + rest.split(sep, 1)[1]
                break
        try:
            parsed = datetime.fromisoformat(main + offset)
        except ValueError:
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


@dataclass(frozen=True)
class NukiLogEntry:
    """Ein Eintrag aus dem Nuki-Aktivitätsprotokoll."""

    id: str
    smartlock_id: int
    device_type: int
    auth_id: Optional[str]
    account_user_id: Optional[int]
    name: str
    action: int
    trigger: int
    state: int
    source: int
    auto_unlock: bool
    date: Optional[datetime]

    @classmethod
    def from_api(cls, raw: dict) -> "NukiLogEntry":
        account_user_id = raw.get("accountUserId")
        return cls(
            id=str(raw.get("id") or ""),
            smartlock_id=_int(raw.get("smartlockId")),
            device_type=_int(raw.get("deviceType"), 0),
            auth_id=str(raw["authId"]) if raw.get("authId") else None,
            account_user_id=_int(account_user_id) if account_user_id is not None else None,
            name=str(raw.get("name") or "").strip(),
            action=_int(raw.get("action")),
            trigger=_int(raw.get("trigger")),
            state=_int(raw.get("state"), 0),
            source=_int(raw.get("source"), 0),
            auto_unlock=bool(raw.get("autoUnlock", False)),
            date=parse_nuki_date(raw.get("date")),
        )

    # --- Aktion -------------------------------------------------------------

    @property
    def action_key(self) -> str:
        table = OPENER_ACTIONS if self.device_type == DEVICE_TYPE_OPENER else LOCK_ACTIONS
        return table.get(self.action, ACTION_OTHER)

    def action_label(self, language: Optional[str] = None) -> str:
        label = ACTION_LABELS[_lang(language)][self.action_key]
        return label.format(code=self.action)

    # --- Auslöser / Quelle / Ergebnis ---------------------------------------

    def trigger_label(self, language: Optional[str] = None) -> str:
        lang = _lang(language)
        label = TRIGGER_LABELS[lang].get(self.trigger)
        if label is None:
            return f"Auslöser {self.trigger}" if lang == "de" else f"Trigger {self.trigger}"
        if self.auto_unlock:
            label += " (Auto Unlock)"
        return label

    def source_label(self, language: Optional[str] = None) -> str:
        lang = _lang(language)
        return SOURCE_LABELS[lang].get(self.source, str(self.source))

    @property
    def success(self) -> bool:
        return self.state == 0

    def result_label(self, language: Optional[str] = None) -> str:
        lang = _lang(language)
        label = STATE_LABELS[lang].get(self.state)
        if label is None:
            return f"Fehler {self.state}" if lang == "de" else f"Error {self.state}"
        return label

    # --- Benutzer -----------------------------------------------------------

    def user(self, language: Optional[str] = None) -> str:
        """Name der Berechtigung (App-Benutzer, Keypad-Code, Fob ...).

        Bei Vorgängen ohne Berechtigung (Drehen am Knauf, Auto-Lock, Türsensor)
        liefert Nuki keinen Namen; dann wird der Auslöser angezeigt.
        """
        if self.name:
            return self.name
        if self.trigger in TRIGGER_LABELS["de"]:
            return self.trigger_label(language)
        return UNKNOWN_USER[_lang(language)]

    @property
    def has_user(self) -> bool:
        return bool(self.name)

    # --- Ausgabe ------------------------------------------------------------

    def summary(self, language: Optional[str] = None) -> str:
        """Kurztext, z.B. 'Aufgesperrt – Max (App)'."""
        lang = _lang(language)
        if self.success:
            text = f"{self.action_label(lang)} – {self.user(lang)}"
        else:
            # Bei Fehlern wäre z.B. "Aufgesperrt" irreführend.
            failed = "Fehlversuch" if lang == "de" else "Failed attempt"
            text = f"{failed} – {self.user(lang)}"
        if self.has_user:
            text += f" ({self.trigger_label(lang)})"
        if not self.success:
            text += f": {self.result_label(lang)}"
        return text[:255]

    def as_dict(self, language: Optional[str] = None) -> dict:
        lang = _lang(language)
        return {
            "id": self.id,
            "timestamp": self.date.isoformat() if self.date else None,
            "user": self.user(lang),
            "auth_id": self.auth_id,
            "action": self.action_key,
            "action_label": self.action_label(lang),
            "trigger": self.trigger_label(lang),
            "source": self.source_label(lang),
            "result": self.result_label(lang),
            "success": self.success,
        }
