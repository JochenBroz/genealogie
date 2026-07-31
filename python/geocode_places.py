#!/usr/bin/env python3
"""
geocode_places.py – Koordinaten für die place-Tabelle per Nominatim (OSM) auflösen (B-006)

Verwendung (aus dem Genealogie-Root):
    python3 python/geocode_places.py --db genealogie.db --list            # nur zeigen, was fehlt (offline)
    python3 python/geocode_places.py --db genealogie.db --dry-run         # Geocoding testen, nichts schreiben
    python3 python/geocode_places.py --db genealogie.db                   # auflösen und schreiben
    python3 python/geocode_places.py --db genealogie.db --limit 5         # nur die ersten 5 offenen Orte
    python3 python/geocode_places.py --db genealogie.db --manual 42 49.514 7.163   # Ort 42 von Hand setzen

Konventionen wie in den übrigen Scripts: sicherer Default (--dry-run empfohlen),
PRAGMA foreign_keys=ON, nur Orte ohne Koordinaten werden angefasst (--force überstimmt).

Nominatim-Policy: max. 1 Anfrage/Sekunde, aussagekräftiger User-Agent. Suchreihenfolge je Ort:
modern_name vor historical_name; Namensteile nach "/" werden als Zusatz versucht ("Kirchlingen/
Kanton Bern" → "Kirchlingen, Kanton Bern"), Länder-Bias aus place.country_code (Default DE).
Mehrdeutige Treffer (mehrere Resultate ähnlicher Güte) landen als WARNUNG im Report → von Hand
prüfen und ggf. per --manual korrigieren.
"""
import argparse
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "genealogie-familienchronik/1.0 (privates Ahnenforschungsprojekt; jochen.broz@googlemail.com)"
DELAY_S = 1.1  # Nominatim-Policy: max 1 req/s


def db_connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def pending_places(conn, force=False):
    where = "" if force else "WHERE lat IS NULL OR lng IS NULL"
    return conn.execute(f"""
        SELECT id, historical_name, modern_name, region, country_code
        FROM place {where} ORDER BY id""").fetchall()


def query_variants(row):
    """Suchbegriffe in absteigender Präferenz."""
    variants = []
    for name in (row["modern_name"], row["historical_name"]):
        if not name:
            continue
        name = name.strip()
        if "/" in name:  # "Kirchlingen/Kanton Bern" → Ortsname + Zusatz
            base, _, extra = name.partition("/")
            variants.append(f"{base.strip()}, {extra.strip()}")
            variants.append(base.strip())
        else:
            variants.append(name)
        if row["region"]:
            variants.insert(0, f"{name}, {row['region']}")
    # Duplikate entfernen, Reihenfolge erhalten
    seen, out = set(), []
    for v in variants:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def nominatim_search(query, country_code):
    params = {"q": query, "format": "jsonv2", "limit": 3, "addressdetails": 0}
    if country_code:
        params["countrycodes"] = country_code.lower()
    url = f"{NOMINATIM_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def geocode_place(row, verbose=False):
    """→ (lat, lng, display_name, warnung|None) oder (None, None, None, grund)"""
    cc = row["country_code"] or "DE"
    for query in query_variants(row):
        results = nominatim_search(query, cc)
        time.sleep(DELAY_S)
        if not results and cc:
            # zweiter Versuch ohne Länder-Bias (z.B. historische Grenzverschiebungen)
            results = nominatim_search(query, None)
            time.sleep(DELAY_S)
        if not results:
            if verbose:
                print(f"    keine Treffer für {query!r}")
            continue
        best = results[0]
        warn = None
        if len(results) > 1:
            imp = [float(r.get("importance", 0)) for r in results]
            if len(imp) > 1 and imp[0] - imp[1] < 0.1:
                alt = "; ".join(r["display_name"] for r in results[1:3])
                warn = f"mehrdeutig (Alternativen: {alt})"
        return float(best["lat"]), float(best["lon"]), best["display_name"], warn
    return None, None, None, "keine Treffer"


def cmd_list(conn, force):
    rows = pending_places(conn, force)
    total = conn.execute("SELECT COUNT(*) FROM place").fetchone()[0]
    print(f"{len(rows)} von {total} Orten ohne Koordinaten:")
    for r in rows:
        extra = f"  (modern: {r['modern_name']})" if r["modern_name"] else ""
        print(f"  [{r['id']:3d}] {r['historical_name']}{extra}  {r['country_code'] or ''}")


def cmd_manual(conn, place_id, lat, lng, dry_run):
    row = conn.execute("SELECT historical_name FROM place WHERE id=?", (place_id,)).fetchone()
    if not row:
        sys.exit(f"FEHLER: place id={place_id} existiert nicht.")
    print(f"[{place_id}] {row['historical_name']} → lat={lat}, lng={lng}")
    if dry_run:
        print("(dry-run, nichts geschrieben)")
        return
    conn.execute("UPDATE place SET lat=?, lng=? WHERE id=?", (lat, lng, place_id))
    conn.commit()
    print("Gespeichert.")


def cmd_geocode(conn, dry_run, limit, force, verbose):
    rows = pending_places(conn, force)
    if limit:
        rows = rows[:limit]
    if not rows:
        print("Nichts zu tun – alle Orte haben Koordinaten.")
        return
    print(f"Geocoding von {len(rows)} Orten via Nominatim (≈{len(rows) * DELAY_S:.0f}s) …\n")
    ok, warned, failed = [], [], []
    for r in rows:
        lat, lng, display, warn = geocode_place(r, verbose)
        label = f"[{r['id']:3d}] {r['historical_name']}"
        if lat is None:
            failed.append(r)
            print(f"FEHLT   {label}: {warn}")
            continue
        if warn:
            warned.append((r, warn))
            print(f"WARNUNG {label}: {warn}")
        print(f"OK      {label} → {lat:.5f}, {lng:.5f}  ({display})")
        ok.append((r["id"], lat, lng))
        if not dry_run:
            conn.execute("UPDATE place SET lat=?, lng=? WHERE id=?", (lat, lng, r["id"]))
            conn.commit()
    print(f"\n── Zusammenfassung ──")
    print(f"aufgelöst: {len(ok)}  ·  davon mehrdeutig (prüfen!): {len(warned)}  ·  ohne Treffer: {len(failed)}")
    if warned:
        print("Mehrdeutige (per --manual korrigierbar):")
        for r, warn in warned:
            print(f"  [{r['id']:3d}] {r['historical_name']}: {warn}")
    if failed:
        print("Ohne Treffer (per --manual nachtragen):")
        for r in failed:
            print(f"  [{r['id']:3d}] {r['historical_name']}")
    if dry_run:
        print("\n(dry-run: es wurde nichts in die Datenbank geschrieben)")


def main():
    ap = argparse.ArgumentParser(description="Koordinaten für place-Tabelle per Nominatim auflösen")
    ap.add_argument("--db", default="genealogie.db")
    ap.add_argument("--dry-run", action="store_true", help="nur anzeigen, nichts schreiben")
    ap.add_argument("--list", action="store_true", help="offene Orte anzeigen (offline)")
    ap.add_argument("--limit", type=int, help="max. Anzahl Orte in diesem Lauf")
    ap.add_argument("--force", action="store_true", help="auch Orte mit vorhandenen Koordinaten neu auflösen")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--manual", nargs=3, metavar=("PLACE_ID", "LAT", "LNG"),
                    help="Koordinaten eines Ortes von Hand setzen")
    args = ap.parse_args()

    conn = db_connect(args.db)
    try:
        if args.manual:
            cmd_manual(conn, int(args.manual[0]), float(args.manual[1]), float(args.manual[2]), args.dry_run)
        elif args.list:
            cmd_list(conn, args.force)
        else:
            cmd_geocode(conn, args.dry_run, args.limit, args.force, args.verbose)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
