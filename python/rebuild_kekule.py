#!/usr/bin/env python3
"""
rebuild_kekule.py
=================
Berechnet alle Kekule-Nummern in der ahnentafel_entry-Tabelle
ab einem Probanden neu, basierend auf den tatsächlichen family_child-Verknüpfungen.

Verwendung:
  python3 rebuild_kekule.py --db genealogie.db --proband 1 --dry-run
  python3 rebuild_kekule.py --db genealogie.db --proband 1
"""

import argparse, sqlite3, math

def get_parents(conn, pid):
    """Gibt (vater_id, mutter_id) für eine Person zurück."""
    row = conn.execute("""
        SELECT f.parent_1_id, f.parent_2_id
        FROM family_child fc JOIN family f ON f.id=fc.family_id
        WHERE fc.child_id=? LIMIT 1
    """, (pid,)).fetchone()
    if not row:
        return None, None
    v, m = row['parent_1_id'], row['parent_2_id']
    def sex(pid2):
        if not pid2: return None
        r = conn.execute("SELECT sex FROM person WHERE id=?", (pid2,)).fetchone()
        return r['sex'] if r else None
    s1, s2 = sex(v), sex(m)
    if s1 == 'F' and s2 == 'M':
        return m, v
    return v, m

def build_kekule(conn, proband_id, max_gen=20):
    """Traversiert den Baum und gibt {person_id: kekule_nr} zurück."""
    result = {}
    def recurse(pid, kekule, gen):
        if gen > max_gen or not pid:
            return
        result[pid] = kekule
        v, m = get_parents(conn, pid)
        if gen < max_gen:
            recurse(v, kekule * 2,     gen + 1)
            recurse(m, kekule * 2 + 1, gen + 1)
    recurse(proband_id, 1, 0)
    return result

def rebuild(db_path, proband_id, dry_run):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    # Ahnentafel-ID für den Probanden
    ahnentafel = conn.execute("SELECT id FROM ahnentafel LIMIT 1").fetchone()
    if not ahnentafel:
        print("Fehler: Keine Ahnentafel gefunden.")
        return
    ahnentafel_id = ahnentafel['id']

    print(f"Proband: id={proband_id}, Ahnentafel-id={ahnentafel_id}")

    # Neue Kekule-Nummern berechnen
    new_kekule = build_kekule(conn, proband_id)
    print(f"Berechnete Vorfahren: {len(new_kekule)}")

    # Alte Kekule-Nummern aus der DB
    old_rows = conn.execute("""
        SELECT person_id, kekule_nr FROM ahnentafel_entry
        WHERE ahnentafel_id=?
    """, (ahnentafel_id,)).fetchall()
    old_kekule = {r['person_id']: r['kekule_nr'] for r in old_rows}

    # Unterschiede ermitteln
    changed = []
    added   = []
    removed = []

    for pid, new_k in new_kekule.items():
        old_k = old_kekule.get(pid)
        if old_k is None:
            added.append((pid, new_k))
        elif old_k != new_k:
            changed.append((pid, old_k, new_k))

    for pid, old_k in old_kekule.items():
        if pid not in new_kekule:
            removed.append((pid, old_k))

    print(f"\nÄnderungen:")
    print(f"  {len(changed)} Kekule-Nummern geändert")
    print(f"  {len(added)} neue Einträge")
    print(f"  {len(removed)} Einträge entfernt")

    if changed:
        print("\nGeänderte Kekule-Nummern:")
        for pid, old_k, new_k in sorted(changed, key=lambda x: x[1]):
            vn = conn.execute("""
                SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
                WHERE pn.person_id=? AND pn.name_part='given' LIMIT 1
            """, (pid,)).fetchone()
            nn = conn.execute("""
                SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
                WHERE pn.person_id=? AND pn.name_part IN ('family','birth_name')
                ORDER BY CASE pn.name_part WHEN 'birth_name' THEN 0 ELSE 1 END LIMIT 1
            """, (pid,)).fetchone()
            name = f"{vn['value'] if vn else '?'} {nn['value'] if nn else '?'}"
            print(f"  id={pid:4d}  {old_k:8d} → {new_k:8d}  {name}")

    if added:
        print(f"\nNeue Einträge ({len(added)}):")
        for pid, k in sorted(added, key=lambda x: x[1]):
            vn = conn.execute("""
                SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
                WHERE pn.person_id=? AND pn.name_part='given' LIMIT 1
            """, (pid,)).fetchone()
            nn = conn.execute("""
                SELECT n.value FROM person_name pn JOIN name n ON n.id=pn.name_id
                WHERE pn.person_id=? AND pn.name_part IN ('family','birth_name')
                ORDER BY CASE pn.name_part WHEN 'birth_name' THEN 0 ELSE 1 END LIMIT 1
            """, (pid,)).fetchone()
            name = f"{vn['value'] if vn else '?'} {nn['value'] if nn else '?'}"
            print(f"  id={pid:4d}  Kekule {k:8d}  {name}")

    if removed:
        print(f"\nEntfernte Einträge ({len(removed)}):")
        for pid, k in sorted(removed, key=lambda x: x[1]):
            print(f"  id={pid:4d}  Kekule {k:8d}")

    if dry_run:
        print("\n🔍 DRY-RUN – keine Änderungen geschrieben")
        conn.close()
        return

    # Änderungen schreiben
    print("\nSchreibe Änderungen...")
    cur = conn.cursor()

    # Alle bestehenden Einträge löschen und neu aufbauen
    cur.execute("DELETE FROM ahnentafel_entry WHERE ahnentafel_id=?", (ahnentafel_id,))

    for pid, kekule in new_kekule.items():
        cur.execute("""
            INSERT INTO ahnentafel_entry (ahnentafel_id, person_id, kekule_nr)
            VALUES (?, ?, ?)
        """, (ahnentafel_id, pid, kekule))

    conn.commit()
    print(f"✓ {len(new_kekule)} Einträge neu geschrieben")
    conn.close()

if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='Kekule-Nummern neu berechnen')
    ap.add_argument('--db', required=True)
    ap.add_argument('--proband', type=int, default=1)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args()
    rebuild(args.db, args.proband, args.dry_run)
