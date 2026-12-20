"""Konstanten der Integration Nuki Protokoll."""

from __future__ import annotations

import logging

DOMAIN = "nuki_log"
LOGGER = logging.getLogger(__package__)

API_BASE_URL = "https://api.nuki.io"

CONF_API_TOKEN = "api_token"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_HISTORY_SIZE = "history_size"
CONF_MANAGE_CODES = "manage_codes"

DEFAULT_SCAN_INTERVAL = 60  # Sekunden
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 3600

DEFAULT_HISTORY_SIZE = 25  # Einträge im Attribut "entries"
MIN_HISTORY_SIZE = 5
MAX_HISTORY_SIZE = 50

# Die Nuki Web API liefert pro Request maximal 50 Log-Einträge.
LOG_FETCH_LIMIT = 50

# Event auf dem HA-Bus für jeden neuen Protokolleintrag (Logbuch + Automationen).
EVENT_NUKI_LOG = "nuki_log_activity"

# Event für Änderungen an Keypad-Codes (Logbuch).
EVENT_NUKI_CODE = "nuki_log_code_changed"

# Keypad-Codes ändern sich selten; alle 5 Minuten neu laden.
CODES_SCAN_INTERVAL = 300

# Seite in der Seitenleiste
PANEL_URL_PATH = "nuki-codes"
PANEL_COMPONENT = "nuki-codes-panel"
STATIC_URL = "/nuki_log_static"
