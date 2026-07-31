#!/usr/bin/env python3
"""
import_ahnen.py
===============
Importiert ahnen_daten_gesamt.json in die Genealogie-SQLite-DB (Schema v3).

Schritte (einzeln steuerbar via --steps):
  1  places    – Orte anlegen
  2  persons   – Personen + Namen
  3  events    – Geburts-, Heirats- und Todestag-Events
  4  families  – Eltern-Kind-Beziehungen aus Kekule ableiten
  5  ahnentafel– Ahnentafel-Einträge (Kekule-Numern)

Verwendung:
  python import_ahnen.py                        # alle Schritte
  python import_ahnen.py --steps 1 2           # nur Schritte 1+2
  python import_ahnen.py --dry-run             # nichts schreiben, nur zeigen
  python import_ahnen.py --verbose             # Details ausgeben
"""

import argparse
import json
import math
import re
import sqlite3
import sys
from pathlib import Path


# ──────────────────────────────────────────────────────────────
# Hilfsfunktionen
# ──────────────────────────────────────────────────────────────

def parse_date(s: str) -> tuple[int|None, int|None, int|None, str]:
    """
    Parst ein Datumsstring aus der JSON-Datei.
    Gibt (year, month, day, confidence) zurück.

    Beispiele:
      '1972-04-25' → (1972, 4, 25, 'exact')
      '1801'       → (1801, None, None, 'exact')
      '1798-12'    → (1798, 12, None, 'exact')
      '1638-1640'  → (1638, None, None, 'estimated')
      'zw. 1675-1680' → (1675, None, None, 'estimated')
      'vor 1598'   → (1598, None, None, 'estimated')
    """
    if not s:
        return None, None, None, 'unknown'
    s = s.strip()

    # YYYY-MM-DD
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', s)
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3)), 'exact'

    # YYYY-MM
    m = re.fullmatch(r'(\d{4})-(\d{2})', s)
    if m:
        return int(m.group(1)), int(m.group(2)), None, 'exact'

    # YYYY
    m = re.fullmatch(r'(\d{4})', s)
    if m:
        return int(m.group(1)), None, None, 'exact'

    # Sonderfälle: erste 4-stellige Zahl extrahieren
    m = re.search(r'(\d{4})', s)
    if m:
        return int(m.group(1)), None, None, 'estimated'

    return None, None, None, 'unknown'


def sex_from_kekule(k: int) -> str | None:
    """Geschlecht aus Kekule-Nummer ableiten."""
    if k == 1:
        return None       # Proband: unbekannt (könnte M oder F sein)
    return 'M' if k % 2 == 0 else 'F'


def get_or_create_place(conn, name: str, cache: dict) -> int | None:
    """Ort in DB holen oder anlegen. Gibt place.id zurück."""
    if not name:
        return None
    name = name.strip()
    if not name:
        return None
    if name in cache:
        return cache[name]
    cur = conn.execute(
        "INSERT OR IGNORE INTO place (historical_name) VALUES (?)", (name,)
    )
    if cur.lastrowid == 0:
        row = conn.execute(
            "SELECT id FROM place WHERE historical_name=?", (name,)
        ).fetchone()
        pid = row[0]
    else:
        pid = cur.lastrowid
    cache[name] = pid
    return pid


def get_or_create_name(conn, value: str, name_part: str, cache: dict) -> int | None:
    """Namens-Eintrag holen oder anlegen."""
    if not value:
        return None
    value = value.strip()
    if not value:
        return None
    key = (value, name_part)
    if key in cache:
        return cache[key]
    cur = conn.execute(
        "INSERT OR IGNORE INTO name (value, name_part) VALUES (?,?)",
        (value, name_part)
    )
    if cur.lastrowid == 0:
        row = conn.execute(
            "SELECT id FROM name WHERE value=? AND name_part=?",
            (value, name_part)
        ).fetchone()
        nid = row[0]
    else:
        nid = cur.lastrowid
    cache[key] = nid
    return nid


# ──────────────────────────────────────────────────────────────
# Import-Schritte
# ──────────────────────────────────────────────────────────────

def step1_places(conn, ahnen: list, dry_run: bool, verbose: bool) -> dict:
    """Schritt 1: Alle Orte anlegen."""
    print("\n── Schritt 1: Orte ──")
    place_cache = {}
    orte = set()

    for a in ahnen:
        if a.get('geburt') and a['geburt'].get('ort'):
            orte.add(a['geburt']['ort'].strip())
        if a.get('tod') and a['tod'].get('ort'):
            orte.add(a['tod']['ort'].strip())
        if a.get('heirat') and a['heirat'].get('ort'):
            orte.add(a['heirat']['ort'].strip())

    orte.discard('')
    print(f"  {len(orte)} eindeutige Orte gefunden")

    if not dry_run:
        for ort in sorted(orte):
            get_or_create_place(conn, ort, place_cache)
        conn.commit()
        print(f"  ✓ {len(place_cache)} Orte in DB angelegt")
    else:
        print(f"  [dry-run] würde {len(orte)} Orte anlegen")
        for ort in sorted(orte)[:5]:
            print(f"    → {ort!r}")
        if len(orte) > 5:
            print(f"    … und {len(orte)-5} weitere")

    return place_cache


def step2_persons(conn, ahnen: list, place_cache: dict,
                  dry_run: bool, verbose: bool) -> dict:
    """Schritt 2: Personen + Namen anlegen."""
    print("\n── Schritt 2: Personen & Namen ──")
    person_map = {}   # kekule_nr → person.id
    name_cache = {}
    count_persons = count_names = 0
    stats = {'no_birth_place': 0, 'no_birth_date': 0, 'estimated_date': 0}

    for a in ahnen:
        k = a['kekule_nr']
        sex = sex_from_kekule(k)

        # Geburtsort
        birth_ort = (a.get('geburt') or {}).get('ort') or ''
        birth_place_id = place_cache.get(birth_ort.strip()) if birth_ort else None
        if not birth_place_id:
            stats['no_birth_place'] += 1

        # Geburtsdatum
        birth_datum = (a.get('geburt') or {}).get('datum') or ''
        by, bm, bd, conf = parse_date(birth_datum)
        if not by:
            stats['no_birth_date'] += 1
        if conf == 'estimated':
            stats['estimated_date'] += 1

        if not dry_run:
            cur = conn.execute("""
                INSERT INTO person
                  (sex, birth_year, birth_month, birth_day,
                   birth_place_id, confidence)
                VALUES (?,?,?,?,?,?)
            """, (sex, by, bm, bd, birth_place_id, conf))
            person_id = cur.lastrowid
            person_map[k] = person_id
            count_persons += 1

            # Vorname(n) – können mehrere sein, durch Leerzeichen getrennt
            vorname = (a.get('vorname') or '').strip()
            if vorname:
                # Einzelne Vornamen aufsplitten (z.B. "Klaus Ingo" → zwei Namen)
                # Aber: "Maria Magdalena" soll als ein Name bleiben, daher
                # wir speichern den ganzen Vornamen-String als einen Eintrag
                nid = get_or_create_name(conn, vorname, 'given', name_cache)
                if nid:
                    conn.execute("""
                        INSERT OR IGNORE INTO person_name
                          (person_id, name_id, name_part, sort_order)
                        VALUES (?,?,?,1)
                    """, (person_id, nid, 'given'))
                    count_names += 1

            # Nachname
            nachname = (a.get('nachname') or '').strip()
            if nachname:
                nid = get_or_create_name(conn, nachname, 'family', name_cache)
                if nid:
                    conn.execute("""
                        INSERT OR IGNORE INTO person_name
                          (person_id, name_id, name_part, sort_order)
                        VALUES (?,?,?,1)
                    """, (person_id, nid, 'family'))
                    count_names += 1

        if verbose and (k <= 15 or k % 100 == 0):
            print(f"  Kekule {k:4d}: {a.get('vorname','')} {a.get('nachname','')} "
                  f"sex={sex or '?'} birth={by or '?'}")

    if not dry_run:
        conn.commit()
        print(f"  ✓ {count_persons} Personen angelegt")
        print(f"  ✓ {count_names} Namens-Zuordnungen")
        print(f"  ℹ {stats['no_birth_date']} ohne Geburtsdatum")
        print(f"  ℹ {stats['no_birth_place']} ohne Geburtsort")
        print(f"  ℹ {stats['estimated_date']} mit geschätztem Datum")
    else:
        print(f"  [dry-run] würde {len(ahnen)} Personen anlegen")

    return person_map


def step3_events(conn, ahnen: list, person_map: dict, place_cache: dict,
                 dry_run: bool, verbose: bool) -> None:
    """Schritt 3: Geburts-, Heirats- und Todesereignisse."""
    print("\n── Schritt 3: Ereignisse ──")
    count = {'birth': 0, 'marriage': 0, 'death': 0}

    # Heirats-Events: pro Ehepaar nur einmal anlegen
    # Kekule 2+3 heirateten → ein gemeinsames event
    # Wir identifizieren Paare: parent_1=2k, parent_2=2k+1
    marriage_events = {}  # (person_kekule_even) → event_id

    for a in ahnen:
        k = a['kekule_nr']
        person_id = person_map.get(k)
        if not person_id:
            continue

        # ── Geburtsevent ──
        gb = a.get('geburt') or {}
        datum = gb.get('datum') or ''
        ort   = (gb.get('ort') or '').strip()
        by, bm, bd, conf = parse_date(datum)

        if by or ort:
            place_id = place_cache.get(ort) if ort else None
            if not dry_run:
                cur = conn.execute("""
                    INSERT INTO event
                      (event_type, year, month, day, place_id, confidence,
                       source)
                    VALUES ('birth',?,?,?,?,?,?)
                """, (by, bm, bd, place_id, conf, 'Ahnentafel JSON'))
                ev_id = cur.lastrowid
                conn.execute("""
                    INSERT OR IGNORE INTO event_participant
                      (event_id, person_id, role, confidence)
                    VALUES (?,?,'newborn',?)
                """, (ev_id, person_id, conf))
                count['birth'] += 1

        # ── Todesevent ──
        tod = a.get('tod') or {}
        if isinstance(tod, dict) and (tod.get('datum') or tod.get('ort')):
            ty, tm, td_d, tconf = parse_date(tod.get('datum') or '')
            tort = (tod.get('ort') or '').strip()
            tplace_id = place_cache.get(tort) if tort else None
            if not dry_run:
                cur = conn.execute("""
                    INSERT INTO event
                      (event_type, year, month, day, place_id, confidence,
                       source)
                    VALUES ('death',?,?,?,?,?,?)
                """, (ty, tm, td_d, tplace_id, tconf, 'Ahnentafel JSON'))
                ev_id = cur.lastrowid
                conn.execute("""
                    INSERT OR IGNORE INTO event_participant
                      (event_id, person_id, role, confidence)
                    VALUES (?,?,'deceased',?)
                """, (ev_id, person_id, tconf))
                count['death'] += 1

        # ── Heiratsevent ──
        # Nur für gerade Kekule (Väter) anlegen – das Paar ist k (Vater) + k+1 (Mutter)
        # Ausnahme: Kekule 1 (Proband) – hat keinen "Paar-Partner" in Kekule-Logik
        heirat = a.get('heirat') or {}
        if isinstance(heirat, dict) and k % 2 == 0 and k > 0:
            hd = heirat.get('datum') or ''
            ho = (heirat.get('ort') or '').strip()
            hy, hm, hday, hconf = parse_date(hd)

            # Mutter-Kekule = k+1
            partner_k    = k + 1
            partner_id   = person_map.get(partner_k)
            hplace_id    = place_cache.get(ho) if ho else None

            if (hy or ho) and not dry_run:
                cur = conn.execute("""
                    INSERT INTO event
                      (event_type, year, month, day, place_id, confidence,
                       source)
                    VALUES ('marriage',?,?,?,?,?,?)
                """, (hy, hm, hday, hplace_id, hconf, 'Ahnentafel JSON'))
                ev_id = cur.lastrowid
                marriage_events[k] = ev_id

                # Vater als Bräutigam
                conn.execute("""
                    INSERT OR IGNORE INTO event_participant
                      (event_id, person_id, role, confidence)
                    VALUES (?,?,'groom',?)
                """, (ev_id, person_id, hconf))

                # Mutter als Braut (falls in DB vorhanden)
                if partner_id:
                    conn.execute("""
                        INSERT OR IGNORE INTO event_participant
                          (event_id, person_id, role, confidence)
                        VALUES (?,?,'bride',?)
                    """, (ev_id, partner_id, hconf))

                count['marriage'] += 1

            # Auch für ungerade Kekule: Heiratsdaten vorhanden aber kein eigenes Event
            # → diese werden über den Partner (gerade Kekule) abgedeckt

    if not dry_run:
        conn.commit()
        for etype, n in count.items():
            print(f"  ✓ {n:3d} {etype}-Events")
    else:
        print(f"  [dry-run] würde Geburts-/Heirats-/Todesereignisse anlegen")

    return marriage_events


def step4_families(conn, ahnen: list, person_map: dict,
                   marriage_events: dict,
                   dry_run: bool, verbose: bool) -> None:
    """
    Schritt 4: Familien aus Kekule-Arithmetik ableiten.

    Für jede Person k > 1:
      Vater   = person_map[2k]   (falls vorhanden)
      Mutter  = person_map[2k+1] (falls vorhanden)
      → family(parent_1=Vater, parent_2=Mutter)
      → family_child(family, child=k)
    """
    print("\n── Schritt 4: Familien & Eltern-Kind-Beziehungen ──")

    # Lookup: kekule → person_id
    kekule_set = {a['kekule_nr'] for a in ahnen}

    count_families = count_children = count_fam_events = 0
    # Speichere angelegte Familien: (parent_1_id, parent_2_id) → family_id
    family_map = {}

    # Alle Kinder sortiert verarbeiten (kleine Kekule zuerst)
    children = sorted([a['kekule_nr'] for a in ahnen if a['kekule_nr'] > 1])

    for k in children:
        child_id = person_map.get(k)
        if not child_id:
            continue

        vater_k  = k * 2
        mutter_k = k * 2 + 1

        vater_id  = person_map.get(vater_k)
        mutter_id = person_map.get(mutter_k)

        # Mindestens ein Elternteil muss bekannt sein
        if not vater_id and not mutter_id:
            if verbose:
                print(f"  Kekule {k}: keine Eltern in DB – überspringe")
            continue

        # Schlüssel für Familien-Dedup
        fam_key = (vater_id, mutter_id)

        if fam_key in family_map:
            fam_id = family_map[fam_key]
        else:
            # Neue Familie anlegen
            # union_type: 'married' wenn Heiratsevent vorhanden, sonst 'unknown'
            has_marriage = vater_k in marriage_events
            union_type   = 'married' if has_marriage else 'unknown'

            if not dry_run:
                cur = conn.execute("""
                    INSERT INTO family
                      (parent_1_id, parent_2_id, union_type, confidence)
                    VALUES (?,?,?,?)
                """, (vater_id, mutter_id, union_type, 'exact'))
                fam_id = cur.lastrowid
                family_map[fam_key] = fam_id
                count_families += 1

                # Heiratsevent mit Familie verknüpfen
                if vater_k in marriage_events:
                    ev_id = marriage_events[vater_k]
                    conn.execute("""
                        INSERT OR IGNORE INTO family_event
                          (family_id, event_id)
                        VALUES (?,?)
                    """, (fam_id, ev_id))
                    count_fam_events += 1

                if verbose and k <= 30:
                    print(f"  Familie angelegt: "
                          f"parent_1={vater_id}(K{vater_k}) "
                          f"parent_2={mutter_id}(K{mutter_k}) "
                          f"union={union_type}")
            else:
                fam_id = -1

        # Kind in Familie eintragen
        if not dry_run and fam_id > 0:
            try:
                conn.execute("""
                    INSERT OR IGNORE INTO family_child
                      (family_id, child_id, relation_type, confidence)
                    VALUES (?,?,'biological','exact')
                """, (fam_id, child_id))
                count_children += 1
            except sqlite3.IntegrityError as e:
                print(f"  ⚠ family_child Fehler Kekule {k}: {e}")

    if not dry_run:
        conn.commit()
        print(f"  ✓ {count_families} Familien angelegt")
        print(f"  ✓ {count_children} Kind-Zuordnungen")
        print(f"  ✓ {count_fam_events} Heiratsereignisse mit Familie verknüpft")
    else:
        print(f"  [dry-run] würde Familien aus Kekule-Arithmetik ableiten")


def step5_ahnentafel(conn, ahnen: list, person_map: dict,
                     dry_run: bool, verbose: bool) -> None:
    """Schritt 5: Ahnentafel-Einträge mit Kekule-Nummern."""
    print("\n── Schritt 5: Ahnentafel ──")

    # Proband = Kekule 1
    root_person_id = person_map.get(1)
    if not root_person_id:
        print("  ⚠ Proband (Kekule 1) nicht gefunden – überspringe")
        return

    if not dry_run:
        cur = conn.execute("""
            INSERT INTO ahnentafel (title, root_person_id)
            VALUES (?,?)
        """, ('Ahnentafel Hoffmann (Import aus JSON)', root_person_id))
        tafel_id = cur.lastrowid
        print(f"  ✓ Ahnentafel angelegt: id={tafel_id}")

        count = 0
        for a in ahnen:
            k = a['kekule_nr']
            person_id = person_map.get(k)
            if not person_id:
                continue
            try:
                conn.execute("""
                    INSERT OR IGNORE INTO ahnentafel_entry
                      (ahnentafel_id, person_id, kekule_nr)
                    VALUES (?,?,?)
                """, (tafel_id, person_id, k))
                count += 1
            except sqlite3.IntegrityError as e:
                print(f"  ⚠ Kekule {k}: {e}")

        conn.commit()
        print(f"  ✓ {count} Kekule-Einträge")
    else:
        print(f"  [dry-run] würde Ahnentafel mit {len(ahnen)} Einträgen anlegen")


# ──────────────────────────────────────────────────────────────
# Verifikation
# ──────────────────────────────────────────────────────────────

def verify(conn) -> None:
    """Zeigt Zusammenfassung der importierten Daten."""
    print("\n── Verifikation ──")
    tables = [
        ('place',             'Orte'),
        ('name',              'Namen (eindeutig)'),
        ('person',            'Personen'),
        ('person_name',       'Namen-Zuordnungen'),
        ('family',            'Familien'),
        ('family_child',      'Kind-Zuordnungen'),
        ('event',             'Ereignisse'),
        ('event_participant', 'Ereignis-Teilnehmer'),
        ('family_event',      'Familie-Ereignis-Links'),
        ('ahnentafel',        'Ahnentafeln'),
        ('ahnentafel_entry',  'Kekule-Einträge'),
    ]
    for table, label in tables:
        n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"  {n:5d}  {label}")

    # Ereignis-Typen aufschlüsseln
    print()
    rows = conn.execute("""
        SELECT event_type, COUNT(*) AS n
        FROM event GROUP BY event_type ORDER BY n DESC
    """).fetchall()
    for etype, n in rows:
        print(f"  {n:5d}  Events vom Typ '{etype}'")

    # Stichprobe: Erwin Karl Hoffmann (Kekule 4)
    print("\n  Stichprobe – Kekule 4 (Erwin Karl Hoffmann):")
    row = conn.execute("""
        SELECT p.id, p.sex, p.birth_year, p.birth_month, p.birth_day,
               pl.historical_name AS ort,
               (SELECT n.value FROM person_name pn
                JOIN name n ON n.id=pn.name_id
                WHERE pn.person_id=p.id AND pn.name_part='given' LIMIT 1) AS vn,
               (SELECT n.value FROM person_name pn
                JOIN name n ON n.id=pn.name_id
                WHERE pn.person_id=p.id AND pn.name_part='family' LIMIT 1) AS nn
        FROM ahnentafel_entry ae
        JOIN person p ON p.id=ae.person_id
        LEFT JOIN place pl ON pl.id=p.birth_place_id
        WHERE ae.kekule_nr=4
    """).fetchone()
    if row:
        print(f"    {row[6]} {row[7]} | sex={row[1]} | "
              f"*{row[2]}-{row[3] or '?'}-{row[4] or '?'} in {row[5] or '?'}")

    # Eltern von Kekule 4
    print("  Eltern von Kekule 4 (via v_vater / v_mutter):")
    for view, label in [('v_vater', 'Vater'), ('v_mutter', 'Mutter')]:
        row = conn.execute(f"""
            SELECT vn.value || ' ' || nn.value AS name
            FROM {view} v
            JOIN ahnentafel_entry ae ON ae.person_id = v.child_id
              AND ae.kekule_nr = 4
            JOIN person p ON p.id = v.{'vater_id' if view=='v_vater' else 'mutter_id'}
            LEFT JOIN person_name pn_vn ON pn_vn.person_id=p.id AND pn_vn.name_part='given'
            LEFT JOIN name vn ON vn.id=pn_vn.name_id
            LEFT JOIN person_name pn_nn ON pn_nn.person_id=p.id AND pn_nn.name_part='family'
            LEFT JOIN name nn ON nn.id=pn_nn.name_id
            LIMIT 1
        """).fetchone()
        print(f"    {label}: {row[0] if row else 'nicht gefunden'}")


# ──────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description='JSON-Ahnentafel → SQLite')
    p.add_argument('--db',       default='genealogie.db',
                   help='SQLite-Datenbankdatei')
    p.add_argument('--json',     default='ahnen_daten_gesamt.json',
                   help='JSON-Quelldatei')
    p.add_argument('--schema',   default='genealogie_schema_v3.sql',
                   help='Schema-SQL-Datei')
    p.add_argument('--steps',    type=int, nargs='+',
                   choices=[1,2,3,4,5],
                   help='Nur bestimmte Schritte ausführen (1-5)')
    p.add_argument('--dry-run',  action='store_true',
                   help='Nichts schreiben, nur zeigen was passieren würde')
    p.add_argument('--verbose',  action='store_true',
                   help='Detaillierte Ausgabe')
    args = p.parse_args()

    steps = set(args.steps) if args.steps else {1,2,3,4,5}

    # DB öffnen / anlegen
    db_path = Path(args.db)
    json_path = Path(args.json)
    schema_path = Path(args.schema)

    if args.dry_run:
        print(f"🔍 DRY-RUN – keine Änderungen an der DB")

    print(f"DB:     {db_path}")
    print(f"JSON:   {json_path}")
    print(f"Schema: {schema_path}")

    if not json_path.exists():
        sys.exit(f"Fehler: JSON-Datei nicht gefunden: {json_path}")

    # Verbindung herstellen
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")

    # Schema anlegen (falls noch nicht vorhanden)
    if schema_path.exists():
        print(f"\nLege Schema an (falls noch nicht vorhanden)…")
        with open(schema_path, encoding='utf-8') as f:
            conn.executescript(f.read())
        n_tables = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table'"
        ).fetchone()[0]
        print(f"  ✓ {n_tables} Tabellen vorhanden")
    else:
        print(f"  ⚠ Schema-Datei nicht gefunden: {schema_path}")
        print(f"    Verwende bestehende DB-Struktur")

    # JSON laden
    with open(json_path, encoding='utf-8') as f:
        data = json.load(f)
    ahnen = data['gesamt_ahnenliste']
    print(f"\n{len(ahnen)} Personen in JSON geladen")

    # Schritte ausführen
    place_cache  = {}
    person_map   = {}
    marriage_evs = {}

    if 1 in steps:
        place_cache = step1_places(conn, ahnen, args.dry_run, args.verbose)

    if 2 in steps:
        # place_cache aus DB laden falls Schritt 1 übersprungen
        if not place_cache:
            rows = conn.execute("SELECT historical_name, id FROM place").fetchall()
            place_cache = {r[0]: r[1] for r in rows}
        person_map = step2_persons(
            conn, ahnen, place_cache, args.dry_run, args.verbose)

    if 3 in steps:
        if not person_map:
            # Aus DB rekonstruieren über ahnentafel_entry
            print("  ℹ person_map aus DB laden…")
            rows = conn.execute(
                "SELECT kekule_nr, person_id FROM ahnentafel_entry"
            ).fetchall()
            person_map = {r[0]: r[1] for r in rows}
        if not place_cache:
            rows = conn.execute("SELECT historical_name, id FROM place").fetchall()
            place_cache = {r[0]: r[1] for r in rows}
        marriage_evs = step3_events(
            conn, ahnen, person_map, place_cache, args.dry_run, args.verbose)

    if 4 in steps:
        if not person_map:
            rows = conn.execute(
                "SELECT kekule_nr, person_id FROM ahnentafel_entry"
            ).fetchall()
            person_map = {r[0]: r[1] for r in rows}
        if not marriage_evs:
            # marriage_events aus event_participant rekonstruieren
            rows = conn.execute("""
                SELECT ae.kekule_nr, ep.event_id
                FROM event_participant ep
                JOIN event e ON e.id=ep.event_id AND e.event_type='marriage'
                JOIN ahnentafel_entry ae ON ae.person_id=ep.person_id
                WHERE ep.role='groom'
            """).fetchall()
            marriage_evs = {r[0]: r[1] for r in rows}
        step4_families(
            conn, ahnen, person_map, marriage_evs, args.dry_run, args.verbose)

    if 5 in steps:
        if not person_map:
            # Beim ersten Lauf person_map noch nicht in DB – aus Schritt 2
            print("  ⚠ person_map leer – Schritt 5 nach Schritt 2 ausführen")
        else:
            step5_ahnentafel(
                conn, ahnen, person_map, args.dry_run, args.verbose)

    if not args.dry_run:
        verify(conn)

    conn.close()
    print("\n✓ Fertig")


if __name__ == '__main__':
    main()
