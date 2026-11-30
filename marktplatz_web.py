#!/usr/bin/env python3
"""
Browser-Oberfläche für marktplatz_suche.py

Start:
    python marktplatz_web.py
Dann öffnet sich automatisch http://localhost:8000 im Browser.

Beide Dateien (marktplatz_suche.py und marktplatz_web.py) müssen im selben
Ordner liegen. Für eBay vorher EBAY_CLIENT_ID / EBAY_CLIENT_SECRET setzen.
"""

import html
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import marktplatz_suche as ms

PORT = 8000

SEITE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Marktplatz-Suche</title>
<style>
  :root {{ --bg:#fff; --fg:#1a1a1a; --muted:#666; --line:#ddd; --accent:#0b6bcb; --card:#f6f7f9; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#16181c; --fg:#eee; --muted:#9aa; --line:#333; --accent:#5aa9ff; --card:#1f2228; }}
  }}
  body {{ font-family: system-ui, sans-serif; background:var(--bg); color:var(--fg);
         max-width:900px; margin:0 auto; padding:16px; }}
  form {{ display:flex; flex-wrap:wrap; gap:10px; align-items:end; background:var(--card);
         padding:14px; border-radius:10px; }}
  label {{ display:flex; flex-direction:column; font-size:13px; color:var(--muted); gap:4px; }}
  input[type=text], input[type=number] {{ padding:8px; border:1px solid var(--line);
         border-radius:6px; background:var(--bg); color:var(--fg); font-size:15px; }}
  .chk {{ flex-direction:row; align-items:center; gap:6px; color:var(--fg); }}
  button {{ padding:9px 18px; border:0; border-radius:6px; background:var(--accent);
           color:#fff; font-size:15px; cursor:pointer; }}
  table {{ width:100%; border-collapse:collapse; margin-top:16px; }}
  th, td {{ text-align:left; padding:8px 6px; border-bottom:1px solid var(--line); font-size:14px; }}
  td.p {{ white-space:nowrap; font-weight:600; }}
  a {{ color:var(--accent); text-decoration:none; }}
  .neu {{ font-size:11px; background:var(--accent); color:#fff; border-radius:4px; padding:1px 5px; }}
  .info {{ color:var(--muted); margin-top:12px; }}
  .tabelle {{ overflow-x:auto; }}
</style></head><body>
<h1>Marktplatz-Suche</h1>
<form method="get" action="/">
  <label>Suchbegriff <input type="text" name="q" value="{q}" required></label>
  <label>Max. Preis (CHF) <input type="number" name="max" value="{maxp}" min="0" step="1"></label>
  <label>Seiten <input type="number" name="seiten" value="{seiten}" min="1" max="10"></label>
  {boxen}
  <button type="submit">Suchen</button>
</form>
{ergebnis}
</body></html>"""


def render(q="", maxp=ms.STANDARD_MAX_PREIS, seiten=ms.STANDARD_SEITEN,
           gewaehlt=None, ergebnis=""):
    gewaehlt = gewaehlt if gewaehlt is not None else list(ms.PLATTFORMEN)
    boxen = "".join(
        f'<label class="chk"><input type="checkbox" name="p" value="{n}"'
        f'{" checked" if n in gewaehlt else ""}> {n}</label>'
        for n in ms.PLATTFORMEN)
    return SEITE.format(q=html.escape(q), maxp=maxp, seiten=seiten,
                        boxen=boxen, ergebnis=ergebnis)


def ergebnis_html(treffer, neu_urls, max_preis):
    if not treffer:
        return '<p class="info">Keine Treffer gefunden.</p>'
    zeilen = []
    for t in treffer:
        marke = ' <span class="neu">NEU</span>' if t.url in neu_urls else ""
        zeilen.append(
            f'<tr><td class="p">CHF {t.preis:,.2f}</td>'
            f'<td>{html.escape(t.plattform)}</td>'
            f'<td><a href="{html.escape(t.url)}" target="_blank" rel="noopener">'
            f'{html.escape(t.titel)}</a>{marke}</td></tr>')
    return (f'<p class="info">{len(treffer)} Treffer bis CHF {max_preis:.0f}</p>'
            '<div class="tabelle"><table><tr><th>Preis</th><th>Plattform</th>'
            '<th>Titel</th></tr>' + "".join(zeilen) + '</table></div>')


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        params = parse_qs(urlparse(self.path).query)
        q = params.get("q", [""])[0].strip()

        if not q:
            seite = render()
        else:
            try:
                maxp = float(params.get("max", [ms.STANDARD_MAX_PREIS])[0])
                seiten = max(1, min(10, int(params.get("seiten", [ms.STANDARD_SEITEN])[0])))
            except ValueError:
                maxp, seiten = ms.STANDARD_MAX_PREIS, ms.STANDARD_SEITEN
            gewaehlt = [p for p in params.get("p", []) if p in ms.PLATTFORMEN]

            alle = []
            for name in gewaehlt:
                alle += ms.PLATTFORMEN[name](q, maxp, seiten)
            ergebnis = sorted({t.url: t for t in alle}.values(), key=lambda t: t.preis)

            gesehen = set(ms.json.loads(ms.SEEN_DATEI.read_text())) \
                if ms.SEEN_DATEI.exists() else set()
            neu = {t.url for t in ergebnis if t.url not in gesehen}
            gesehen.update(t.url for t in ergebnis)
            ms.SEEN_DATEI.write_text(ms.json.dumps(sorted(gesehen)))

            seite = render(q, int(maxp), seiten, gewaehlt,
                           ergebnis_html(ergebnis, neu, maxp))

        daten = seite.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(daten)))
        self.end_headers()
        self.wfile.write(daten)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    server = HTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://localhost:{PORT}"
    print(f"Läuft auf {url}  (Beenden mit Strg+C)")
    threading.Timer(0.7, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBeendet.")
