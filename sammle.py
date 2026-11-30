#!/usr/bin/env python3
"""Liest suchen.json, fragt alle Plattformen ab und schreibt daten/resultate.json.
Wird von GitHub Actions automatisch ausgeführt (siehe .github/workflows/suche.yml)."""

import datetime
import json
from pathlib import Path

import marktplatz_suche as ms

ZIEL = Path("daten/resultate.json")

cfg = json.loads(Path("suchen.json").read_text(encoding="utf-8"))

# Bisherige Treffer laden, um "erstmals gesehen" zu behalten
alt = {}
if ZIEL.exists():
    try:
        alt = {r["url"]: r for r in json.loads(ZIEL.read_text(encoding="utf-8")).get("treffer", [])}
    except (json.JSONDecodeError, KeyError):
        alt = {}

jetzt = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
treffer = {}

for s in cfg["suchen"]:
    namen = [n for n in s.get("plattformen", list(ms.PLATTFORMEN)) if n in ms.PLATTFORMEN]
    for name in namen:
        print(f"Suche '{s['begriff']}' auf {name} ...")
        try:
            gefunden = ms.PLATTFORMEN[name](s["begriff"], s["max_preis"], s.get("seiten", 2))
        except Exception as e:  # eine kaputte Plattform soll nicht alles stoppen
            print(f"  Fehler bei {name}: {e}")
            continue
        for t in gefunden:
            treffer[t.url] = {
                "suche": s["begriff"],
                "plattform": t.plattform,
                "titel": t.titel,
                "preis": t.preis,
                "url": t.url,
                "erstmals": alt.get(t.url, {}).get("erstmals", jetzt),
            }

ZIEL.parent.mkdir(exist_ok=True)
ZIEL.write_text(
    json.dumps({"aktualisiert": jetzt, "treffer": sorted(treffer.values(), key=lambda r: r["preis"])},
               ensure_ascii=False, indent=1),
    encoding="utf-8",
)
print(f"{len(treffer)} Treffer gespeichert.")
