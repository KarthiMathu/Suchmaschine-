#!/usr/bin/env python3
"""
Marktplatz-Suche: Tutti, Ricardo, eBay (+ erweiterbar)

Beispiel:
    python marktplatz_suche.py "Rennvelo" --max-preis 500
    python marktplatz_suche.py "Nikon Z6" --max-preis 900 --seiten 3 --nur-neue

Installation:
    pip install requests

eBay (offizielle API, optional):
    Entwickler-Account auf developer.ebay.com, dann Umgebungsvariablen setzen:
    EBAY_CLIENT_ID und EBAY_CLIENT_SECRET

HINWEIS: Tutti und Ricardo haben keine öffentliche API. Das Skript liest die
in die Seite eingebetteten JSON-Daten (__NEXT_DATA__). Ändern die Seiten ihr
Layout, muss ggf. die URL oder der Parser angepasst werden. Bitte Nutzungs-
bedingungen beachten und nicht zu häufig abfragen.
"""

import argparse
import base64
import csv
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import requests

# ------------------------- Einstellungen -------------------------
STANDARD_MAX_PREIS = 1000       # CHF
STANDARD_SEITEN = 2             # Seiten pro Plattform
PAUSE_SEKUNDEN = 2              # Pause zwischen Anfragen (höflich bleiben)
SEEN_DATEI = Path("gesehen.json")
CSV_DATEI = Path("treffer.csv")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "de-CH,de;q=0.9",
}
# -----------------------------------------------------------------


@dataclass
class Treffer:
    plattform: str
    titel: str
    preis: float
    url: str


# ---------- Hilfsfunktionen ----------
def preis_parsen(wert):
    """Wandelt 1200, '1\'200.–', 'CHF 99.50' oder {'amount': ..} in float um."""
    if wert is None:
        return None
    if isinstance(wert, (int, float)):
        return float(wert)
    if isinstance(wert, dict):
        for k in ("amount", "value", "price", "current"):
            if k in wert:
                return preis_parsen(wert[k])
        return None
    if isinstance(wert, str):
        s = wert.replace("'", "").replace("’", "").replace(",", ".")
        m = re.search(r"\d+(?:\.\d+)?", s)
        return float(m.group()) if m else None
    return None


def next_data(html):
    m = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>',
        html, re.S)
    return json.loads(m.group(1)) if m else None


def inserate_finden(daten):
    """Durchsucht beliebiges JSON nach Objekten, die wie Inserate aussehen
    (Titel + Preis + Link/Slug/ID)."""
    gefunden = []

    def rekursiv(x):
        if isinstance(x, dict):
            titel = x.get("title") or x.get("subject") or x.get("name")
            preis = x.get("price") or x.get("currentPrice") or x.get("buyNowPrice")
            if isinstance(titel, str) and preis is not None and \
                    any(k in x for k in ("id", "slug", "url", "link", "uri")):
                gefunden.append(x)
            for v in x.values():
                rekursiv(v)
        elif isinstance(x, list):
            for v in x:
                rekursiv(v)

    rekursiv(daten)
    return gefunden


def seite_holen(url):
    r = requests.get(url, headers=HEADERS, timeout=20)
    r.raise_for_status()
    return r.text


# ---------- Plattformen ----------
def suche_tutti(query, max_preis, seiten):
    treffer = []
    for seite in range(1, seiten + 1):
        url = f"https://www.tutti.ch/de/li/ganze-schweiz?q={quote(query)}&o={seite}"
        try:
            daten = next_data(seite_holen(url))
        except requests.RequestException as e:
            print(f"[tutti] Fehler: {e}", file=sys.stderr)
            break
        if not daten:
            print("[tutti] Keine Daten gefunden (Layout geändert?)", file=sys.stderr)
            break
        for x in inserate_finden(daten):
            preis = preis_parsen(x.get("price"))
            if preis is None or preis > max_preis:
                continue
            titel = x.get("title") or x.get("subject")
            link = x.get("url") or x.get("link")
            if not link:
                link = f"https://www.tutti.ch/de/vi/{x.get('slug') or x.get('id')}"
            elif link.startswith("/"):
                link = "https://www.tutti.ch" + link
            treffer.append(Treffer("Tutti", titel, preis, link))
        time.sleep(PAUSE_SEKUNDEN)
    return treffer


def suche_ricardo(query, max_preis, seiten):
    treffer = []
    for seite in range(1, seiten + 1):
        url = f"https://www.ricardo.ch/de/s/{quote(query)}/?page={seite}"
        try:
            daten = next_data(seite_holen(url))
        except requests.RequestException as e:
            print(f"[ricardo] Fehler: {e}", file=sys.stderr)
            break
        if not daten:
            print("[ricardo] Keine Daten gefunden (Layout geändert?)", file=sys.stderr)
            break
        for x in inserate_finden(daten):
            preis = preis_parsen(x.get("price") or x.get("currentPrice")
                                 or x.get("buyNowPrice"))
            if preis is None or preis > max_preis:
                continue
            titel = x.get("title") or x.get("name")
            link = x.get("url") or x.get("link") or f"/de/a/{x.get('id')}"
            if link.startswith("/"):
                link = "https://www.ricardo.ch" + link
            treffer.append(Treffer("Ricardo", titel, preis, link))
        time.sleep(PAUSE_SEKUNDEN)
    return treffer


def suche_ebay(query, max_preis, seiten):
    cid = os.environ.get("EBAY_CLIENT_ID")
    secret = os.environ.get("EBAY_CLIENT_SECRET")
    if not cid or not secret:
        print("[ebay] Übersprungen: EBAY_CLIENT_ID / EBAY_CLIENT_SECRET fehlen.",
              file=sys.stderr)
        return []
    auth = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    try:
        tok = requests.post(
            "https://api.ebay.com/identity/v1/oauth2/token",
            headers={"Authorization": f"Basic {auth}",
                     "Content-Type": "application/x-www-form-urlencoded"},
            data={"grant_type": "client_credentials",
                  "scope": "https://api.ebay.com/oauth/api_scope"},
            timeout=20)
        tok.raise_for_status()
        token = tok.json()["access_token"]
    except requests.RequestException as e:
        print(f"[ebay] Login fehlgeschlagen: {e}", file=sys.stderr)
        return []

    treffer = []
    for seite in range(seiten):
        try:
            r = requests.get(
                "https://api.ebay.com/buy/browse/v1/item_summary/search",
                headers={"Authorization": f"Bearer {token}",
                         "X-EBAY-C-MARKETPLACE-ID": "EBAY_CH"},
                params={"q": query, "limit": 50, "offset": seite * 50,
                        "filter": f"price:[..{max_preis}],priceCurrency:CHF"},
                timeout=20)
            r.raise_for_status()
        except requests.RequestException as e:
            print(f"[ebay] Fehler: {e}", file=sys.stderr)
            break
        for it in r.json().get("itemSummaries", []):
            preis = preis_parsen(it.get("price"))
            if preis is not None and preis <= max_preis:
                treffer.append(Treffer("eBay", it["title"], preis, it["itemWebUrl"]))
        time.sleep(PAUSE_SEKUNDEN)
    return treffer


# Weitere Plattformen hier ergänzen (gleiche Signatur) und eintragen:
PLATTFORMEN = {
    "tutti": suche_tutti,
    "ricardo": suche_ricardo,
    "ebay": suche_ebay,
}


# ---------- Hauptprogramm ----------
def main():
    p = argparse.ArgumentParser(description="Preissuche auf Schweizer Marktplätzen")
    p.add_argument("suchbegriff")
    p.add_argument("--max-preis", type=float, default=STANDARD_MAX_PREIS)
    p.add_argument("--seiten", type=int, default=STANDARD_SEITEN)
    p.add_argument("--plattformen", nargs="+", default=list(PLATTFORMEN),
                   choices=list(PLATTFORMEN))
    p.add_argument("--nur-neue", action="store_true",
                   help="Nur Inserate zeigen, die noch nie gemeldet wurden")
    a = p.parse_args()

    gesehen = set(json.loads(SEEN_DATEI.read_text())) if SEEN_DATEI.exists() else set()

    alle = []
    for name in a.plattformen:
        print(f"Suche auf {name} ...")
        alle += PLATTFORMEN[name](a.suchbegriff, a.max_preis, a.seiten)

    # Duplikate entfernen, nach Preis sortieren
    einzigartig = {t.url: t for t in alle}.values()
    ergebnis = sorted(einzigartig, key=lambda t: t.preis)

    neu = [t for t in ergebnis if t.url not in gesehen]
    anzeigen = neu if a.nur_neue else ergebnis

    print(f"\n{len(anzeigen)} Treffer bis CHF {a.max_preis:.0f} "
          f"({len(neu)} neu)\n")
    for t in anzeigen:
        marke = "NEU " if t.url not in gesehen else "    "
        print(f"{marke}CHF {t.preis:>8.2f} | {t.plattform:<8} | {t.titel[:60]}")
        print(f"{'':>20}{t.url}")

    with CSV_DATEI.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Plattform", "Titel", "Preis_CHF", "Link"])
        for t in anzeigen:
            w.writerow([t.plattform, t.titel, t.preis, t.url])

    gesehen.update(t.url for t in ergebnis)
    SEEN_DATEI.write_text(json.dumps(sorted(gesehen)))
    print(f"\nGespeichert in {CSV_DATEI}")


if __name__ == "__main__":
    main()
