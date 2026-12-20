# Nuki Protokoll für Home Assistant

Custom Integration, die das **Aktivitätsprotokoll** deiner Nuki-Geräte über die
**Nuki Web API** (`https://api.nuki.io`) in Home Assistant anzeigt – inklusive
**welcher Benutzer** (App-Benutzer, Keypad-Code, Fob, Fingerabdruck …) den Vorgang
ausgelöst hat.

Die Nuki-Kernintegration von Home Assistant spricht lokal mit der Bridge und kennt
den auslösenden Benutzer nicht. Diese Integration ergänzt sie und ersetzt sie nicht.

## Was du bekommst

Pro Nuki-Gerät (Smart Lock, Opener, Smart Door) ein Gerät mit:

| Entität | Inhalt |
|---|---|
| `sensor.<schloss>_letzte_aktivitat` | Letzter Vorgang als Text, z. B. `Aufgesperrt – Max (App)`. Attribute: `user`, `action`, `trigger`, `source`, `result`, `timestamp` und `entries` (die letzten N Vorgänge als Liste) |
| `sensor.<schloss>_letzter_benutzer` | Name der letzten Berechtigung, die einen Vorgang ausgelöst hat |
| `sensor.<schloss>_zeitpunkt_letzte_aktivitat` | Zeitstempel des letzten Vorgangs |
| `event.<schloss>_aktivitat` | Ereignis pro neuem Vorgang; `event_type` = Aktion (`unlock`, `lock`, `unlatch`, `door_opened` …), Attribute mit Benutzer, Auslöser, Ergebnis |

Außerdem:

* **Logbuch:** Jeder neue Vorgang erscheint im HA-Logbuch, z. B.
  `Haustür – Aufgesperrt – Max (App)`.
* **Bus-Event `nuki_log_activity`** für Automationen, Daten: `smartlock_id`,
  `lock_name`, `message`, `user`, `action`, `action_label`, `trigger`, `source`,
  `result`, `success`, `timestamp`, `auth_id`, `id`.

Fehlversuche (z. B. falscher Keypad-Code) werden als `Fehlversuch – <Name>: Ungültiger Code`
angezeigt. Vorgänge ohne Berechtigung (Drehen am Knauf, Auto-Lock, Türsensor) zeigen
statt eines Namens den Auslöser.

## Installation

1. Ordner `custom_components/nuki_log` nach `<config>/custom_components/nuki_log`
   kopieren (oder dieses Repository in HACS als benutzerdefiniertes Repository hinzufügen).
2. Home Assistant neu starten.
3. **Einstellungen → Geräte & Dienste → Integration hinzufügen → „Nuki Protokoll“**.
4. Nuki Web API Token eingeben.

### API-Token erzeugen

In [web.nuki.io](https://web.nuki.io) → Menü → **API** → **API-Token generieren**.
Benötigte Berechtigungen (Scopes):

* Smartlocks anzeigen
* Aktivitätsprotokoll anzeigen

Weitere Rechte sind nicht nötig – die Integration liest nur.

### Optionen

| Option | Standard | Bedeutung |
|---|---|---|
| Abfrageintervall | 60 s | Wie oft das Protokoll abgerufen wird (min. 30 s) |
| Einträge im Attribut „entries“ | 25 | Länge der Liste für Dashboards (5–50) |

## Dashboard-Beispiel

Markdown-Karte, die das Protokoll als Tabelle zeigt (Entität anpassen):

```yaml
type: markdown
title: Haustür – Protokoll
content: >
  | Zeit | Benutzer | Aktion | Auslöser | Ergebnis |
  |---|---|---|---|---|
  {% for e in state_attr('sensor.haustur_letzte_aktivitat', 'entries') or [] -%}
  | {{ as_timestamp(e.timestamp) | timestamp_custom('%d.%m. %H:%M') }} | {{ e.user }} | {{ e.action_label }} | {{ e.trigger }} | {{ '✅' if e.success else '❌ ' ~ e.result }} |
  {% endfor %}
```

Alternativ eine **Logbuch-Karte** mit `event.<schloss>_aktivitat` oder einfach die
Seite **Logbuch** in der Seitenleiste.

## Automationsbeispiel

Benachrichtigung, wenn ein bestimmter Benutzer aufsperrt:

```yaml
triggers:
  - trigger: state
    entity_id: event.haustur_aktivitat
conditions:
  - condition: state
    entity_id: event.haustur_aktivitat
    attribute: event_type
    state: unlock
  - condition: state
    entity_id: event.haustur_aktivitat
    attribute: user
    state: Gast Code
actions:
  - action: notify.notify
    data:
      message: "Haustür wurde mit dem Gast-Code aufgesperrt."
```

## Grenzen

* **Cloud-Polling:** Vorgänge erscheinen mit bis zu einem Abfrageintervall Verzögerung.
  Logbuch und Event zeigen den Zeitpunkt der Erkennung; die echte Zeit steht im
  Attribut `timestamp`.
* Pro Abfrage werden die letzten 50 Einträge gelesen. Passieren zwischen zwei Abfragen
  mehr als 50 Vorgänge, fehlen die ältesten davon im Logbuch (nicht im Nuki-Protokoll).
* Vorgänge während HA nicht läuft, landen nicht im Logbuch/Event, sind aber im
  Sensor-Attribut `entries` sichtbar.
* Benutzernamen kommen aus der Nuki-Berechtigung (`name` im Log). Für die App heißt
  das der Name des Nuki-Kontos, für Keypad-Codes der Name des Codes.

## Entwicklung / Tests

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest -q          # Config-Flow, Entitäten, Events, Logbuch, Reauth (Nuki-API gemockt)
python3 tests/check_log_entry.py       # Auswertung der Log-Einträge ohne HA
```
