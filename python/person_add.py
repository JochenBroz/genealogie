#!/usr/bin/env python3
"""
person_add.py  v2
=================
Personen in die Genealogie-Datenbank einfügen oder aktualisieren.
Unterstützt beliebig viele Einträge pro JSON-Datei.

Verwendung:
  python person_add.py import.json --db genealogie.db
  python person_add.py import.json --db genealogie.db --dry-run
  python person_add.py import.json --db genealogie.db --verbose

IDs nachschlagen (vor dem Import):
  sqlite3 genealogie.db "SELECT * FROM v_person_full WHERE nachname='Broz';"
  sqlite3 genealogie.db "SELECT id, parent_1_id, parent_2_id FROM family;"
  sqlite3 genealogie.db "SELECT id, event_type, year FROM event WHERE year=1934;"
  sqlite3 genealogie.db "SELECT role, event_type FROM event_role ORDER BY event_type;"
"""

import argparse, json, re, sqlite3, sys
from pathlib import Path


# ──────────────────────────────────────────────────────────────
# Hilfsfunktionen
# ──────────────────────────────────────────────────────────────

def parse_date(s):
    """Datumsstring → (year, month, day, confidence)."""
    if not s:
        return None, None, None, 'unknown'
    s = s.strip()
    # \d{1,2}: auch einstellige Monate/Tage akzeptieren ("1997-5-3"),
    # sonst gehen beim Web-UI-Speichern vorhandene Monat/Tag-Werte verloren (F-001)
    m = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', s)
    if m: return int(m[1]), int(m[2]), int(m[3]), 'exact'
    m = re.fullmatch(r'(\d{4})-(\d{1,2})', s)
    if m: return int(m[1]), int(m[2]), None, 'exact'
    m = re.fullmatch(r'(\d{4})', s)
    if m: return int(m[1]), None, None, 'exact'
    m = re.search(r'(\d{4})', s)
    if m: return int(m[1]), None, None, 'estimated'
    return None, None, None, 'unknown'


def upsert_place(conn, name, cache):
    if not name or not name.strip(): return None
    name = name.strip()
    if name in cache: return cache[name]
    cur = conn.execute("INSERT OR IGNORE INTO place (historical_name) VALUES (?)", (name,))
    pid = cur.lastrowid or conn.execute(
        "SELECT id FROM place WHERE historical_name=?", (name,)).fetchone()[0]
    cache[name] = pid
    return pid


def upsert_name(conn, value, name_part, cache):
    if not value or not value.strip(): return None
    value = value.strip()
    key = (value, name_part)
    if key in cache: return cache[key]
    cur = conn.execute("INSERT OR IGNORE INTO name (value, name_part) VALUES (?,?)", (value, name_part))
    nid = cur.lastrowid or conn.execute(
        "SELECT id FROM name WHERE value=? AND name_part=?", (value, name_part)).fetchone()[0]
    cache[key] = nid
    return nid


def exists(conn, table, id_):
    return bool(conn.execute(f"SELECT 1 FROM {table} WHERE id=?", (id_,)).fetchone())


def role_ok(conn, role, event_id):
    return bool(conn.execute("""
        SELECT 1 FROM event_role er JOIN event e ON e.id=?
        WHERE er.role=? AND (er.event_type=e.event_type OR er.event_type IS NULL)
    """, (event_id, role)).fetchone())


def short(conn, person_id):
    row = conn.execute("""
        SELECT p.birth_year,
          (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
           WHERE pn.person_id=p.id AND pn.name_part='given'  LIMIT 1),
          (SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
           WHERE pn.person_id=p.id AND pn.name_part='family' LIMIT 1)
        FROM person p WHERE p.id=?""", (person_id,)).fetchone()
    if not row: return f"id={person_id} (unbekannt)"
    return f"id={person_id} {row[1] or '?'} {row[2] or '?'} *{row[0] or '?'}"


# ──────────────────────────────────────────────────────────────
# Beziehungen verarbeiten (gemeinsam für add + update)
# ──────────────────────────────────────────────────────────────

def process_beziehungen(conn, person_id, sex, beziehungen, verbose):
    """Verarbeitet die 'beziehungen'-Liste für eine Person."""
    for bez in beziehungen:
        typ = bez.get('typ')

        # ── kind_von_family ──────────────────────────────────
        if typ == 'kind_von_family':
            fid = bez['family_id']
            conn.execute("""
                INSERT OR IGNORE INTO family_child
                  (family_id, child_id, relation_type, confidence)
                VALUES (?, ?, ?, 'exact')
            """, (fid, person_id,
                  bez.get('relation_type', 'biological')))
            if verbose:
                print(f"    → Kind von Familie id={fid} "
                      f"[{bez.get('relation_type','biological')}]")

        # ── elternteil_von ───────────────────────────────────
        elif typ == 'elternteil_von':
            cid = bez['child_id']
            # Gibt es schon eine Familie für dieses Kind?
            existing = conn.execute("""
                SELECT f.id, f.parent_1_id, f.parent_2_id
                FROM family f JOIN family_child fc ON fc.family_id=f.id
                WHERE fc.child_id=?
            """, (cid,)).fetchone()
            if existing:
                fam_id, p1, p2 = existing
                if p1 is None:
                    conn.execute("UPDATE family SET parent_1_id=? WHERE id=?",
                                 (person_id, fam_id))
                    if verbose: print(f"    → parent_1 in Familie id={fam_id} gesetzt")
                elif p2 is None:
                    conn.execute("UPDATE family SET parent_2_id=? WHERE id=?",
                                 (person_id, fam_id))
                    if verbose: print(f"    → parent_2 in Familie id={fam_id} gesetzt")
                else:
                    print(f"    ⚠ Kind id={cid} hat bereits zwei Elternteile – überspringe")
            else:
                p1 = person_id if sex in ('M', None) else None
                p2 = person_id if sex == 'F' else None
                cur = conn.execute("""
                    INSERT INTO family (parent_1_id, parent_2_id, union_type, confidence)
                    VALUES (?, ?, 'unknown', 'exact')
                """, (p1, p2))
                fam_id = cur.lastrowid
                conn.execute("""
                    INSERT OR IGNORE INTO family_child
                      (family_id, child_id, relation_type, confidence)
                    VALUES (?, ?, 'biological', 'exact')
                """, (fam_id, cid))
                if verbose:
                    print(f"    → Neue Familie id={fam_id} angelegt, "
                          f"Kind id={cid} eingetragen")

        # ── event_teilnehmer ─────────────────────────────────
        elif typ == 'event_teilnehmer':
            eid  = bez['event_id']
            role = bez['rolle']
            conf = bez.get('confidence', 'exact')
            note = bez.get('notizen')
            conn.execute("""
                INSERT OR IGNORE INTO event_participant
                  (event_id, person_id, role, confidence, notes)
                VALUES (?, ?, ?, ?, ?)
            """, (eid, person_id, role, conf, note))
            if verbose:
                print(f"    → Event id={eid} [{role}]"
                      + (f" – {note}" if note else ""))


# ──────────────────────────────────────────────────────────────
# Aktionen
# ──────────────────────────────────────────────────────────────

def do_add(conn, entry, place_cache, name_cache, dry_run, verbose):
    gb     = entry.get('geburt') or {}
    gb_ort = (gb.get('ort') or '').strip()
    by, bm, bd, conf = parse_date(gb.get('datum') or '')
    sex    = entry.get('sex') or None

    if dry_run:
        print(f"    [dry-run] Person anlegen: "
              f"{entry.get('vorname','?')} {entry.get('nachname','?')} "
              f"sex={sex or '?'} *{by or '?'} in {gb_ort or '?'}")
        # Beziehungen im dry-run ebenfalls anzeigen
        heirat = entry.get('heirat') or {}
        if isinstance(heirat, dict) and heirat.get('partner_id'):
            print(f"    [dry-run] Heirat mit person_id={heirat['partner_id']} "
                  f"→ Familie wird angelegt")
        for bez in entry.get('beziehungen', []):
            typ = bez.get('typ')
            if typ == 'kind_von_family':
                print(f"    [dry-run] Kind von family_id={bez['family_id']} "
                      f"[{bez.get('relation_type','biological')}]")
            elif typ == 'elternteil_von':
                print(f"    [dry-run] Elternteil von person_id={bez['child_id']}")
            elif typ == 'event_teilnehmer':
                print(f"    [dry-run] Teilnehmer an event_id={bez['event_id']} "
                      f"[{bez.get('rolle','?')}]")
        return None

    birth_place_id = upsert_place(conn, gb_ort, place_cache)

    cur = conn.execute("""
        INSERT INTO person (sex, birth_year, birth_month, birth_day,
                            birth_place_id, confidence, notes)
        VALUES (?,?,?,?,?,?,?)
    """, (sex, by, bm, bd, birth_place_id, conf, entry.get('notizen')))
    pid = cur.lastrowid

    # Vor- und Nachname
    for field, part in [('vorname','given'), ('nachname','family'),
                         ('geburtsname','birth_name')]:
        val = (entry.get(field) or '').strip()
        if val:
            nid = upsert_name(conn, val, part, name_cache)
            conn.execute("""
                INSERT OR IGNORE INTO person_name
                  (person_id, name_id, name_part, sort_order)
                VALUES (?,?,?,1)
            """, (pid, nid, part))

    # Geburtsevent
    if by or gb_ort:
        cur2 = conn.execute("""
            INSERT INTO event (event_type, year, month, day, place_id,
                               confidence, source)
            VALUES ('birth',?,?,?,?,?,'Manueller Import')
        """, (by, bm, bd, birth_place_id, conf))
        conn.execute("""
            INSERT OR IGNORE INTO event_participant
              (event_id, person_id, role, confidence)
            VALUES (?,?,'newborn',?)
        """, (cur2.lastrowid, pid, conf))

    # Todesevent
    tod = entry.get('tod') or {}
    if isinstance(tod, dict) and (tod.get('datum') or tod.get('ort')):
        ty, tm, td, tc = parse_date(tod.get('datum') or '')
        tp = upsert_place(conn, (tod.get('ort') or '').strip(), place_cache)
        cur2 = conn.execute("""
            INSERT INTO event (event_type, year, month, day, place_id,
                               confidence, source)
            VALUES ('death',?,?,?,?,?,'Manueller Import')
        """, (ty, tm, td, tp, tc))
        conn.execute("""
            INSERT OR IGNORE INTO event_participant
              (event_id, person_id, role, confidence)
            VALUES (?,?,'deceased',?)
        """, (cur2.lastrowid, pid, tc))

    # Heirat
    heirat = entry.get('heirat') or {}
    if isinstance(heirat, dict) and (heirat.get('datum') or heirat.get('ort')):
        hy, hm, hd, hc = parse_date(heirat.get('datum') or '')
        hp = upsert_place(conn, (heirat.get('ort') or '').strip(), place_cache)
        partner_id = heirat.get('partner_id')
        cur2 = conn.execute("""
            INSERT INTO event (event_type, year, month, day, place_id,
                               confidence, source)
            VALUES ('marriage',?,?,?,?,?,'Manueller Import')
        """, (hy, hm, hd, hp, hc))
        ev_id = cur2.lastrowid
        rolle     = 'groom' if sex=='M' else 'bride' if sex=='F' else 'participant'
        r_partner = 'bride' if sex=='M' else 'groom' if sex=='F' else 'participant'
        conn.execute("""
            INSERT OR IGNORE INTO event_participant
              (event_id, person_id, role, confidence)
            VALUES (?,?,?,?)
        """, (ev_id, pid, rolle, hc))
        if partner_id:
            conn.execute("""
                INSERT OR IGNORE INTO event_participant
                  (event_id, person_id, role, confidence)
                VALUES (?,?,?,?)
            """, (ev_id, partner_id, r_partner, hc))
            p1 = pid if sex=='M' else partner_id
            p2 = partner_id if sex=='M' else pid
            row = conn.execute(
                "SELECT id FROM family WHERE parent_1_id=? AND parent_2_id=?",
                (p1, p2)).fetchone()
            if row:
                fam_id = row[0]
                if verbose: print(f"    → Bestehende Familie id={fam_id} gefunden")
            else:
                cur3 = conn.execute("""
                    INSERT INTO family (parent_1_id, parent_2_id,
                                       union_type, confidence)
                    VALUES (?,?,'married',?)
                """, (p1, p2, hc))
                fam_id = cur3.lastrowid
                if verbose: print(f"    → Neue Familie angelegt: id={fam_id}")
            conn.execute("""
                INSERT OR IGNORE INTO family_event (family_id, event_id)
                VALUES (?,?)
            """, (fam_id, ev_id))

    # Beziehungen
    process_beziehungen(conn, pid, sex,
                        entry.get('beziehungen', []), verbose)
    return pid


def do_update(conn, entry, place_cache, name_cache, dry_run, verbose):
    pid = entry['person_id']
    sex_row = conn.execute("SELECT sex FROM person WHERE id=?", (pid,)).fetchone()
    sex = sex_row[0] if sex_row else None

    if dry_run:
        print(f"    [dry-run] Person aktualisieren: {short(conn, pid)}")
        heirat = entry.get('heirat') or {}
        if isinstance(heirat, dict) and heirat.get('partner_id'):
            print(f"    [dry-run] Heirat mit person_id={heirat['partner_id']} "
                  f"→ Familie wird angelegt")
        for bez in entry.get('beziehungen', []):
            typ = bez.get('typ')
            if typ == 'kind_von_family':
                print(f"    [dry-run] Kind von family_id={bez['family_id']} "
                      f"[{bez.get('relation_type','biological')}]")
            elif typ == 'elternteil_von':
                print(f"    [dry-run] Elternteil von person_id={bez['child_id']}")
            elif typ == 'event_teilnehmer':
                print(f"    [dry-run] Teilnehmer an event_id={bez['event_id']} "
                      f"[{bez.get('rolle','?')}]")
        return

    updates = {}
    if 'sex' in entry:
        updates['sex'] = entry['sex']
        sex = entry['sex']
    if 'notizen' in entry:
        updates['notes'] = entry['notizen']

    gb = entry.get('geburt') or {}
    if gb.get('datum'):
        by, bm, bd, conf = parse_date(gb['datum'])
        if by:  updates['birth_year']  = by
        if bm:  updates['birth_month'] = bm
        if bd:  updates['birth_day']   = bd
        updates['confidence'] = conf
    if gb.get('ort'):
        updates['birth_place_id'] = upsert_place(
            conn, gb['ort'].strip(), place_cache)

    if updates:
        cols = ', '.join(f"{k}=?" for k in updates)
        conn.execute(f"UPDATE person SET {cols} WHERE id=?",
                     list(updates.values()) + [pid])
        if verbose:
            for k, v in updates.items():
                print(f"    → {k} = {v!r}")

    # Namen ergänzen
    for field, part in [('vorname','given'), ('nachname','family'),
                         ('geburtsname','birth_name')]:
        val = (entry.get(field) or '').strip()
        if val:
            nid = upsert_name(conn, val, part, name_cache)
            conn.execute("""
                INSERT OR IGNORE INTO person_name
                  (person_id, name_id, name_part, sort_order)
                VALUES (?,?,?,1)
            """, (pid, nid, part))
            if verbose: print(f"    → Name [{part}] = {val!r}")

    # Beziehungen – jetzt auch im update-Pfad unterstützt
    process_beziehungen(conn, pid, sex,
                        entry.get('beziehungen', []), verbose)


# ──────────────────────────────────────────────────────────────
# Validierung
# ──────────────────────────────────────────────────────────────

def validate(conn, entry, idx):
    errs = []
    action = entry.get('action')
    if action not in ('add', 'update'):
        errs.append(f"  [{idx}] 'action' muss 'add' oder 'update' sein "
                    f"(gefunden: {action!r})")
        return errs

    if action == 'update':
        pid = entry.get('person_id')
        if not pid:
            errs.append(f"  [{idx}] 'update' benötigt 'person_id'")
        elif not exists(conn, 'person', pid):
            errs.append(f"  [{idx}] person_id={pid} nicht in DB")

    if action == 'add':
        if not entry.get('vorname') and not entry.get('nachname'):
            errs.append(f"  [{idx}] Mindestens 'vorname' oder 'nachname' "
                        f"erforderlich")
        sex = entry.get('sex')
        if sex and sex not in ('M', 'F', 'X'):
            errs.append(f"  [{idx}] 'sex' muss M, F oder X sein")

    heirat = entry.get('heirat') or {}
    if isinstance(heirat, dict) and heirat.get('partner_id'):
        if not exists(conn, 'person', heirat['partner_id']):
            errs.append(f"  [{idx}] heirat.partner_id={heirat['partner_id']} "
                        f"nicht in DB")

    for bez in entry.get('beziehungen', []):
        typ = bez.get('typ')
        if typ == 'kind_von_family':
            fid = bez.get('family_id')
            if not fid: errs.append(f"  [{idx}] kind_von_family: 'family_id' fehlt")
            elif not exists(conn, 'family', fid):
                errs.append(f"  [{idx}] family_id={fid} nicht in DB")
            rt = bez.get('relation_type', 'biological')
            if rt not in ('biological','adoptive','step','foster'):
                errs.append(f"  [{idx}] relation_type '{rt}' ungültig")
        elif typ == 'elternteil_von':
            cid = bez.get('child_id')
            if not cid: errs.append(f"  [{idx}] elternteil_von: 'child_id' fehlt")
            elif not exists(conn, 'person', cid):
                errs.append(f"  [{idx}] child_id={cid} nicht in DB")
        elif typ == 'event_teilnehmer':
            eid  = bez.get('event_id')
            role = bez.get('rolle')
            if not eid:  errs.append(f"  [{idx}] event_teilnehmer: 'event_id' fehlt")
            elif not exists(conn, 'event', eid):
                errs.append(f"  [{idx}] event_id={eid} nicht in DB")
            if not role: errs.append(f"  [{idx}] event_teilnehmer: 'rolle' fehlt")
            elif eid and exists(conn, 'event', eid) and not role_ok(conn, role, eid):
                errs.append(f"  [{idx}] Rolle '{role}' passt nicht zum Event-Typ")
        else:
            errs.append(f"  [{idx}] Unbekannter Beziehungstyp: {typ!r}")

    return errs


# ──────────────────────────────────────────────────────────────
# Hauptprogramm
# ──────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description='Personen in Genealogie-DB einfügen / aktualisieren',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    ap.add_argument('json_file')
    ap.add_argument('--db',      default='genealogie.db')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    src = Path(args.json_file)
    if not src.exists():
        sys.exit(f"Fehler: {src} nicht gefunden")

    with open(src, encoding='utf-8') as f:
        try:
            entries = json.load(f)
        except json.JSONDecodeError as e:
            sys.exit(f"JSON-Fehler: {e}")

    if not isinstance(entries, list):
        sys.exit("JSON muss eine Liste sein: [ { ... }, { ... } ]")

    print(f"DB:   {args.db}")
    print(f"JSON: {src}  ({len(entries)} Einträge)")
    if args.dry_run:
        print("🔍 DRY-RUN – keine Änderungen werden geschrieben\n")

    conn = sqlite3.connect(args.db)
    conn.execute("PRAGMA foreign_keys = ON")

    pc = {r[0]: r[1] for r in conn.execute("SELECT historical_name, id FROM place")}
    nc = {(r[0],r[1]): r[2] for r in conn.execute("SELECT value, name_part, id FROM name")}

    # Phase 1: Validierung
    print("── Phase 1: Validierung ──")
    all_errors = []
    for i, e in enumerate(entries, 1):
        all_errors.extend(validate(conn, e, i))
    if all_errors:
        print(f"  {len(all_errors)} Fehler:\n")
        for err in all_errors: print(err)
        print("\nAbbruch – JSON korrigieren und erneut versuchen.")
        conn.close(); sys.exit(1)
    print(f"  ✓ Alle {len(entries)} Einträge valide\n")

    # Phase 2: Import
    print("── Phase 2: Import ──")
    n_add = n_upd = n_err = 0
    for i, entry in enumerate(entries, 1):
        action = entry.get('action')
        label  = f"{entry.get('vorname','')} {entry.get('nachname','')}".strip() \
                 or f"Eintrag {i}"
        try:
            if action == 'add':
                pid = do_add(conn, entry, pc, nc, args.dry_run, args.verbose)
                if not args.dry_run:
                    print(f"  ✓ ADD  {label} → person_id={pid}")
                n_add += 1
            elif action == 'update':
                do_update(conn, entry, pc, nc, args.dry_run, args.verbose)
                if not args.dry_run:
                    print(f"  ✓ UPD  person_id={entry['person_id']}  {label}")
                n_upd += 1
        except Exception as e:
            print(f"  ✗ FEHLER Eintrag {i} ({label}): {e}")
            conn.rollback()
            n_err += 1

    if not args.dry_run:
        conn.commit()

    print(f"\n── Ergebnis ──")
    print(f"  {n_add}  hinzugefügt")
    print(f"  {n_upd}  aktualisiert")
    if n_err: print(f"  {n_err}  Fehler")
    conn.close()
    print("\n✓ Fertig")


if __name__ == '__main__':
    main()
