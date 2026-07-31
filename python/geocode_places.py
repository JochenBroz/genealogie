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
import math
import sqlite3
import sys
import time
import urllib.parse
import urllib.request

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "genealogie-familienchronik/1.0 (privates Ahnenforschungsprojekt; jochen.broz@googlemail.com)"
DELAY_S = 1.1  # Nominatim-Policy: max 1 req/s

# Umkreis-Bias: die Familie stammt überwiegend aus dem Raum Neunkirchen/St. Wendel.
# Kandidaten innerhalb des Radius werden nach Distanz bevorzugt statt nach
# Nominatim-"importance" (sonst gewinnt z.B. Frankfurt-Altstadt gegen Altstadt/Saar).
DEFAULT_NEAR = (49.344, 7.180)   # Neunkirchen/Saar
DEFAULT_RADIUS_KM = 80.0


def haversine_km(lat1, lng1, lat2, lng2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def dedupe_candidates(results, min_dist_km=3.0):
    """Kandidaten, die praktisch derselbe Ort sind (PLZ-Varianten etc.), zusammenfassen."""
    out = []
    for cand in results:
        lat, lng = float(cand["lat"]), float(cand["lon"])
        if any(haversine_km(lat, lng, float(o["lat"]), float(o["lon"])) < min_dist_km for o in out):
            continue
        out.append(cand)
    return out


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
    params = {"q": query, "format": "jsonv2", "limit": 5, "addressdetails": 0}
    if country_code:
        params["countrycodes"] = country_code.lower()
    url = f"{NOMINATIM_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def pick_candidate(results, near, radius_km):
    """Kandidatenwahl: im Umkreis nach Distanz, sonst nach importance.
    → (best, warnung|None)"""
    cands = dedupe_candidates(results)
    if near:
        def dist(c):
            return haversine_km(near[0], near[1], float(c["lat"]), float(c["lon"]))
        inside = sorted((c for c in cands if dist(c) <= radius_km), key=dist)
        if inside:
            best = inside[0]
            warn = None
            if len(inside) > 1:
                alt = "; ".join(f"{c['display_name']} ({dist(c):.0f} km)" for c in inside[1:3])
                warn = f"mehrere Orte im Umkreis – gewählt: {best['display_name']} ({dist(best):.0f} km); Alternativen: {alt}"
            return best, warn
        best = cands[0]
        warn = None
        if len(cands) > 1:
            alt = "; ".join(c["display_name"] for c in cands[1:3])
            warn = f"außerhalb des Umkreises – gewählt: {best['display_name']}; Alternativen: {alt}"
        elif dist(best) > radius_km:
            warn = f"außerhalb des Umkreises ({dist(best):.0f} km) – gewählt: {best['display_name']}"
        return best, warn
    best = cands[0]
    warn = None
    if len(cands) > 1:
        imp = [float(c.get("importance", 0)) for c in cands]
        if imp[0] - imp[1] < 0.1:
            alt = "; ".join(c["display_name"] for c in cands[1:3])
            warn = f"mehrdeutig – gewählt: {best['display_name']}; Alternativen: {alt}"
    return best, warn


def geocode_place(row, near, radius_km, verbose=False):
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
        best, warn = pick_candidate(results, near, radius_km)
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


def cmd_geocode(conn, dry_run, limit, force, verbose, near, radius_km, write_warned=False):
    rows = pending_places(conn, force)
    if limit:
        rows = rows[:limit]
    if not rows:
        print("Nichts zu tun – alle Orte haben Koordinaten.")
        return
    if near:
        print(f"Umkreis-Bias: {near[0]:.3f}, {near[1]:.3f} (Radius {radius_km:.0f} km)")
    print(f"Geocoding von {len(rows)} Orten via Nominatim (≈{len(rows) * DELAY_S:.0f}s) …\n")
    ok, warned, failed = [], [], []
    for r in rows:
        lat, lng, display, warn = geocode_place(r, near, radius_km, verbose)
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
        # Sicherer Default: Orte mit Warnung werden NICHT geschrieben,
        # erst nach Prüfung via --write-warned (oder einzeln per --manual).
        if not dry_run and (not warn or write_warned):
            conn.execute("UPDATE place SET lat=?, lng=? WHERE id=?", (lat, lng, r["id"]))
            conn.commit()
    print(f"\n── Zusammenfassung ──")
    print(f"aufgelöst: {len(ok)}  ·  davon mit Warnung: {len(warned)}  ·  ohne Treffer: {len(failed)}")
    if warned and not dry_run:
        if write_warned:
            print("(Orte mit Warnung wurden geschrieben: --write-warned aktiv)")
        else:
            print("(Orte mit Warnung wurden NICHT geschrieben – prüfen, dann --write-warned oder --manual)")
    if warned:
        print("Mit Warnung:")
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
    ap.add_argument("--near", default=f"{DEFAULT_NEAR[0]},{DEFAULT_NEAR[1]}",
                    help="Bezugspunkt 'lat,lng' für Umkreis-Bias (Default: Neunkirchen/Saar)")
    ap.add_argument("--radius", type=float, default=DEFAULT_RADIUS_KM,
                    help=f"Umkreis-Radius in km (Default {DEFAULT_RADIUS_KM:.0f})")
    ap.add_argument("--no-near", action="store_true", help="Umkreis-Bias abschalten (Ranking nach importance)")
    ap.add_argument("--write-warned", action="store_true",
                    help="auch Treffer mit Warnung schreiben (Default: nur eindeutige)")
    args = ap.parse_args()

    near = None
    if not args.no_near:
        try:
            lat_s, lng_s = args.near.split(",")
            near = (float(lat_s), float(lng_s))
        except ValueError:
            sys.exit("FEHLER: --near erwartet 'lat,lng', z.B. --near 49.344,7.180")

    conn = db_connect(args.db)
    try:
        if args.manual:
            cmd_manual(conn, int(args.manual[0]), float(args.manual[1]), float(args.manual[2]), args.dry_run)
        elif args.list:
            cmd_list(conn, args.force)
        else:
            cmd_geocode(conn, args.dry_run, args.limit, args.force, args.verbose, near, args.radius,
                        write_warned=args.write_warned)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
