# Nuki Protokoll für Home Assistant

Custom Integration, die das **Aktivitätsprotokoll** deiner Nuki-Geräte über die
**Nuki Web API** (`https://api.nuki.io`) in Home Assistant anzeigt – inklusive
**welcher Benutzer** (App-Benutzer, Keypad-Code, Fob, Fingerabdruck …) den Vorgang
ausgelöst hat.

Optional verwaltet sie außerdem die **Keypad-Codes** deiner Schlösser: anlegen,
bearbeiten, aktivieren/deaktivieren und löschen – über eine eigene Seite in der
Seitenleiste und über HA-Aktionen.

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

Für die Code-Verwaltung zusätzlich:

* Smartlock-Berechtigungen verwalten (Codes anlegen, ändern, löschen)

Ohne dieses Recht bleibt die Integration rein lesend; die Code-Verwaltung meldet dann
beim Speichern „Der Nuki-Token darf keine Codes ändern“.

### Optionen

| Option | Standard | Bedeutung |
|---|---|---|
| Abfrageintervall | 60 s | Wie oft das Protokoll abgerufen wird (min. 30 s) |
| Einträge im Attribut „entries“ | 25 | Länge der Liste für Dashboards (5–50) |
| Keypad-Codes verwalten | aus | Seite „Nuki Codes“ und Aktionen für Keypad-Codes |

## Keypad-Codes verwalten

Nach dem Einschalten der Option erscheint in der Seitenleiste **„Nuki Codes“**
(nur für Administratoren sichtbar). Dort siehst du alle Keypad-Codes mit Gültigkeit,
Wochentagen, Zeitfenster, letzter Benutzung und Status, kannst suchen und filtern und
Codes anlegen, bearbeiten, aktivieren/deaktivieren oder löschen. Die Codes selbst sind
verdeckt und werden erst per Klick angezeigt.

Regeln für Codes (von Nuki vorgegeben): 6 Ziffern, keine 0, nicht mit 12 beginnend.
„Zufällig“ erzeugt einen freien Code. Namen haben höchstens 32 Zeichen.

Nuki führt Änderungen asynchron aus. Die Integration liest nach jeder Änderung so lange
nach, bis sie bei Nuki sichtbar ist (bis ca. 16 Sekunden). Dauert es länger, meldet die
Seite das; die Änderung erscheint dann beim nächsten Laden.

Jede Änderung landet im **Logbuch**, mit dem HA-Benutzer, der sie gemacht hat,
z. B. `Vereinsheim Haupteingang – Code „Gast Samstag“ angelegt (von Max)`.

Der Tab **„Protokoll“** auf derselben Seite zeigt alle Vorgänge (Zeit, Benutzer, Aktion,
Weg, Ergebnis) mit Suche und Filter nach Erfolg/Fehlversuch. Er aktualisiert sich bei
neuen Vorgängen selbst; „Ältere Einträge laden“ holt weitere 50 Einträge direkt von Nuki.
Über „Protokoll“ an einem Code oder einen Klick auf einen Benutzernamen siehst du nur die
Vorgänge dieses Codes.

Klartext-Codes stehen nur auf dieser Seite und in der Antwort von
`nuki_log.list_keypad_codes` – nie in Entitäten oder deren Attributen.

### Aktionen

| Aktion | Zweck |
|---|---|
| `nuki_log.list_keypad_codes` | Alle Codes als Antwort (optional ohne Klartext-Code) |
| `nuki_log.create_keypad_code` | Code anlegen; ohne `code` wird ein Zufallscode erzeugt und zurückgegeben |
| `nuki_log.update_keypad_code` | Name, Code, Aktiv, Gültigkeit, Wochentage, Zeitfenster ändern |
| `nuki_log.delete_keypad_code` | Code löschen |

Alle Aktionen sind nur für Administratoren (oder Automationen/Skripte) erlaubt.

Beispiel: Gast-Code für Samstagnachmittag anlegen und per Push verschicken:

```yaml
actions:
  - action: nuki_log.create_keypad_code
    data:
      name: Gast Samstag
      valid_until: "2026-12-27 20:00:00"
      weekdays: [sat]
      time_from: "14:00"
      time_until: "18:00"
    response_variable: neu
  - action: notify.notify
    data:
      message: "Gast-Code: {{ neu.code }}"
```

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
* Die Code-Verwaltung ist bisher nur gegen eine nachgebaute Nuki-API getestet. Erste
  echte Änderungen am besten mit einem Test-Code machen.
* Benutzernamen kommen aus der Nuki-Berechtigung (`name` im Log). Für die App heißt
  das der Name des Nuki-Kontos, für Keypad-Codes der Name des Codes.

## Entwicklung / Tests

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest -q          # Config-Flow, Entitäten, Events, Logbuch, Reauth, Codes (Nuki-API gemockt)
python3 tests/check_log_entry.py       # Auswertung der Log-Einträge ohne HA
```
