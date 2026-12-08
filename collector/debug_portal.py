"""Tijdelijk: bewaar de ruwe HTML van een paar portaalpagina's, om te zien hoe Notubiz de
stemmingen nu opmaakt (sinds 2026-11-23 vindt notubiz_parse_meeting geen chart_-blokken meer).

    python collector/debug_portal.py <uitvoermap> [meeting_id ...]

Gaat via de relay als NOTUBIZ_RELAY/RELAY_KEY gezet zijn, net als collect.py.
"""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import collect  # noqa: E402

out = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".tmp/portal")
out.mkdir(parents=True, exist_ok=True)
mids = sys.argv[2:] or ["1488191", "1394577"]   # 6 mei 2026 en een oudere met digitale stemmingen
for mid in mids:
    url = f"{collect.SOURCE['public']}/vergadering/{mid}"
    html = collect.try_text(url)
    if html is None:
        print(f"{mid}: niet opgehaald ({collect.http_log_summary()})")
        continue
    (out / f"{mid}.html").write_text(html, encoding="utf-8")
    print(f"{mid}: {len(html)} tekens, chart_={html.count('chart_')}, in_favor={html.count('in_favor')}, "
          f"geparst={len(collect.notubiz_parse_meeting(html))} stemmingen")
    i = html.find('id="chart_')
    if i >= 0:
        print(f"--- fragment {mid} ---")
        print(html[max(0, i - 300):i + 2500].replace("\n", "⏎\n"))
        print("--- einde fragment ---")
