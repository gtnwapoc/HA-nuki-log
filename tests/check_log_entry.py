import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parents[1] / "custom_components" / "nuki_log"))
import log_entry as le  # noqa: E402

raw = [
    {"id": "a3", "smartlockId": 1, "deviceType": 4, "authId": "x1", "name": "Max",
     "action": 1, "trigger": 5, "state": 0, "autoUnlock": False,
     "date": "2026-12-20T08:15:30.000Z", "source": 0},
    {"id": "a2", "smartlockId": 1, "deviceType": 4, "name": "",
     "action": 2, "trigger": 6, "state": 0, "date": "2026-12-20T07:00:00Z"},
    {"id": "a1", "smartlockId": 1, "deviceType": 4, "name": "Gast Code",
     "action": 1, "trigger": 255, "state": 224, "date": "2026-12-19T22:00:00.5Z", "source": 1},
    {"id": "o1", "smartlockId": 2, "deviceType": 2, "name": "Anna",
     "action": 3, "trigger": 5, "state": 0, "date": "2026-12-20T09:00:00.000Z"},
    {"id": "z", "action": 999, "trigger": 77, "date": None},
]
entries = [le.NukiLogEntry.from_api(r) for r in raw]
for e in entries:
    print(e.summary("de"), "|", e.summary("en"), "|", e.date)

assert entries[0].summary("de") == "Aufgesperrt – Max (App)"
assert entries[1].summary("de") == "Zugesperrt – Auto-Lock"
assert entries[2].summary("de") == "Fehlversuch – Gast Code (Keypad): Ungültiger Code"
assert entries[3].action_key == "electric_strike"
assert entries[4].action_key == "other" and entries[4].date is None
assert entries[4].user("de") == "Unbekannt"
assert entries[2].date is not None
d = entries[0].as_dict("de")
assert d["user"] == "Max" and d["timestamp"] == "2026-12-20T08:15:30+00:00"
print("OK")
