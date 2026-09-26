#!/usr/bin/env python3
"""
person_add.py  v3
=================
Personen in die Genealogie-Datenbank einfügen oder aktualisieren.
Unterstützt beliebig viele Einträge pro JSON-Datei.

Neu in v3 (abwärtskompatibel):
  "ref": "kurzname"          – neue Person unter einem Kurznamen merken;
                               spätere Einträge verweisen mit "@kurzname"
                               überall dort, wo eine person_id erwartet wird
                               (person_id, heirat.partner_id, child_id, eltern).
  {"typ": "kind_von", "eltern": [id|"@ref", id|"@ref"]}
                             – Kind einer Familie aus diesen Eltern; die
                               Familie wird gesucht oder angelegt.
  "heirat": {...} | [{...}, {...}]
                             – auch mehrere Ehen; auch ohne Datum/Ort, sobald
                               partner_id angegeben ist. "typ": married
                               (Default) | partnership | unknown
                               (nur married erzeugt ein marriage-Ereignis).
  update verarbeitet jetzt auch "tod" (nur wenn noch keins existiert) und "heirat".
  "notizen_anhaengen": "..." – hängt an bestehende person.notes an (statt
                               zu ersetzen wie "notizen").
  "quelle": "..."            – event.source für alle Ereignisse des Eintrags
                               (Default: 'Manueller Import').
  Validierung warnt vor möglichen Dubletten (gleicher Vor-/Nachname, ±2 Jahre).
  Ein Fehler in Phase 2 verwirft jetzt den gesamten Lauf (alles oder nichts).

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


def is_ref(v):
    return isinstance(v, str) and v.startswith('@')


def resolve(v, refs):
    """'@kurzname' → person_id aus refs, sonst unverändert."""
    return refs[v[1:]] if is_ref(v) else v


def heiraten(entry):
    h = entry.get('heirat')
    if not h: return []
    return h if isinstance(h, list) else [h]


def person_sex(conn, pid):
    r = conn.execute("SELECT sex FROM person WHERE id=?", (pid,)).fetchone()
    return r[0] if r else None


def find_or_create_family(conn, a, b, sex_a, union_type, conf, verbose):
    """Familie mit genau diesen Eltern (Reihenfolge egal) suchen oder anlegen.
    b darf None sein (nur ein bekannter Elternteil)."""
    if b is None:
        row = conn.execute("""SELECT id FROM family WHERE
            (parent_1_id=? AND parent_2_id IS NULL) OR
            (parent_2_id=? AND parent_1_id IS NULL)""", (a, a)).fetchone()
    else:
        row = conn.execute("""SELECT id FROM family WHERE
            (parent_1_id=? AND parent_2_id=?) OR
            (parent_1_id=? AND parent_2_id=?)""", (a, b, b, a)).fetchone()
    if row:
        if union_type == 'married':
            conn.execute("UPDATE family SET union_type='married' "
                         "WHERE id=? AND union_type='unknown'", (row[0],))
        if verbose: print(f"    → Bestehende Familie id={row[0]} gefunden")
        return row[0]
    # Konvention wie bisher: Mann = parent_1, Frau = parent_2
    p1, p2 = (b, a) if sex_a == 'F' else (a, b)
    cur = conn.execute("""INSERT INTO family (parent_1_id, parent_2_id,
                          union_type, confidence) VALUES (?,?,?,?)""",
                       (p1, p2, union_type, conf))
    if verbose: print(f"    → Neue Familie angelegt: id={cur.lastrowid}")
    return cur.lastrowid


def add_death(conn, pid, tod, place_cache, source):
    ty, tm, td, tc = parse_date(tod.get('datum') or '')
    tp = upsert_place(conn, (tod.get('ort') or '').strip(), place_cache)
    cur = conn.execute("""
        INSERT INTO event (event_type, year, month, day, place_id,
                           confidence, source, notes)
        VALUES ('death',?,?,?,?,?,?,?)
    """, (ty, tm, td, tp, tc, source, tod.get('notizen')))
    conn.execute("""
        INSERT OR IGNORE INTO event_participant
          (event_id, person_id, role, confidence)
        VALUES (?,?,'deceased',?)
    """, (cur.lastrowid, pid, tc))


def add_marriage(conn, pid, sex, heirat, place_cache, source, refs, verbose):
    union_type = heirat.get('typ', 'married')
    partner_id = resolve(heirat.get('partner_id'), refs)
    ev_id = None
    if union_type == 'married':
        hy, hm, hd, hc = parse_date(heirat.get('datum') or '')
        hp = upsert_place(conn, (heirat.get('ort') or '').strip(), place_cache)
        cur = conn.execute("""
            INSERT INTO event (event_type, year, month, day, place_id,
                               confidence, source, notes)
            VALUES ('marriage',?,?,?,?,?,?,?)
        """, (hy, hm, hd, hp, hc, source, heirat.get('notizen')))
        ev_id = cur.lastrowid
        rolle     = 'groom' if sex=='M' else 'bride' if sex=='F' else 'participant'
        r_partner = 'bride' if sex=='M' else 'groom' if sex=='F' else 'participant'
        conn.execute("""INSERT OR IGNORE INTO event_participant
              (event_id, person_id, role, confidence) VALUES (?,?,?,?)""",
                     (ev_id, pid, rolle, hc))
        if partner_id:
            conn.execute("""INSERT OR IGNORE INTO event_participant
                  (event_id, person_id, role, confidence) VALUES (?,?,?,?)""",
                         (ev_id, partner_id, r_partner, hc))
    if partner_id:
        fam_id = find_or_create_family(conn, pid, partner_id, sex, union_type,
                                       'exact', verbose)
        if ev_id:
            conn.execute("INSERT OR IGNORE INTO family_event (family_id, event_id) "
                         "VALUES (?,?)", (fam_id, ev_id))


# ──────────────────────────────────────────────────────────────
# Beziehungen verarbeiten (gemeinsam für add + update)
# ──────────────────────────────────────────────────────────────

def process_beziehungen(conn, person_id, sex, beziehungen, verbose, refs=None):
    """Verarbeitet die 'beziehungen'-Liste für eine Person."""
    refs = refs or {}
    for bez in beziehungen:
        typ = bez.get('typ')

        # ── kind_von (v3) ────────────────────────────────────
        if typ == 'kind_von':
            eltern = [resolve(e, refs) for e in bez['eltern'] if e is not None]
            a = eltern[0]
            b = eltern[1] if len(eltern) > 1 else None
            fid = find_or_create_family(conn, a, b, person_sex(conn, a),
                                        'unknown', 'exact', verbose)
            conn.execute("""
                INSERT OR IGNORE INTO family_child
                  (family_id, child_id, relation_type, confidence)
                VALUES (?, ?, ?, ?)
            """, (fid, person_id, bez.get('relation_type', 'biological'),
                  bez.get('confidence', 'exact')))
            if verbose:
                print(f"    → Kind von Familie id={fid}")
            continue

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
            cid = resolve(bez['child_id'], refs)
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

def dry_run_print(conn, entry, refs):
    for h in heiraten(entry):
        if h.get('partner_id'):
            print(f"    [dry-run] {h.get('typ','married')} mit person_id="
                  f"{h['partner_id']} {h.get('datum') or ''}")
    tod = entry.get('tod') or {}
    if tod.get('datum') or tod.get('ort'):
        print(f"    [dry-run] Tod {tod.get('datum') or '?'} in {tod.get('ort') or '?'}")
    for bez in entry.get('beziehungen', []):
        typ = bez.get('typ')
        if typ == 'kind_von_family':
            print(f"    [dry-run] Kind von family_id={bez['family_id']} "
                  f"[{bez.get('relation_type','biological')}]")
        elif typ == 'kind_von':
            print(f"    [dry-run] Kind von {bez['eltern']} "
                  f"[{bez.get('relation_type','biological')}]")
        elif typ == 'elternteil_von':
            print(f"    [dry-run] Elternteil von person_id={bez['child_id']}")
        elif typ == 'event_teilnehmer':
            print(f"    [dry-run] Teilnehmer an event_id={bez['event_id']} "
                  f"[{bez.get('rolle','?')}]")


def do_add(conn, entry, place_cache, name_cache, dry_run, verbose, refs=None):
    refs = refs if refs is not None else {}
    gb     = entry.get('geburt') or {}
    gb_ort = (gb.get('ort') or '').strip()
    by, bm, bd, conf = parse_date(gb.get('datum') or '')
    sex    = entry.get('sex') or None
    source = entry.get('quelle') or 'Manueller Import'

    if dry_run:
        print(f"    [dry-run] Person anlegen: "
              f"{entry.get('vorname','?')} {entry.get('nachname','?')} "
              f"sex={sex or '?'} *{by or '?'} in {gb_ort or '?'}")
        dry_run_print(conn, entry, refs)
        if entry.get('ref'):
            refs[entry['ref']] = f"neu:{entry['ref']}"
        return None

    birth_place_id = upsert_place(conn, gb_ort, place_cache)

    cur = conn.execute("""
        INSERT INTO person (sex, birth_year, birth_month, birth_day,
                            birth_place_id, confidence, notes)
        VALUES (?,?,?,?,?,?,?)
    """, (sex, by, bm, bd, birth_place_id, conf, entry.get('notizen')))
    pid = cur.lastrowid
    if entry.get('ref'):
        refs[entry['ref']] = pid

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
            VALUES ('birth',?,?,?,?,?,?)
        """, (by, bm, bd, birth_place_id, conf, source))
        conn.execute("""
            INSERT OR IGNORE INTO event_participant
              (event_id, person_id, role, confidence)
            VALUES (?,?,'newborn',?)
        """, (cur2.lastrowid, pid, conf))

    # Todesevent
    tod = entry.get('tod') or {}
    if isinstance(tod, dict) and (tod.get('datum') or tod.get('ort')):
        add_death(conn, pid, tod, place_cache, source)

    # Heirat(en)
    for h in heiraten(entry):
        if h.get('datum') or h.get('ort') or h.get('partner_id'):
            add_marriage(conn, pid, sex, h, place_cache, source, refs, verbose)

    # Beziehungen
    process_beziehungen(conn, pid, sex,
                        entry.get('beziehungen', []), verbose, refs)
    return pid


def do_update(conn, entry, place_cache, name_cache, dry_run, verbose, refs=None):
    refs = refs if refs is not None else {}
    source = entry.get('quelle') or 'Manueller Import'

    if dry_run:
        pid = entry['person_id']
        if is_ref(pid):
            print(f"    [dry-run] Person aktualisieren: {pid} (neu in dieser Datei)")
        else:
            print(f"    [dry-run] Person aktualisieren: {short(conn, pid)}")
        dry_run_print(conn, entry, refs)
        return

    pid = resolve(entry['person_id'], refs)
    sex = person_sex(conn, pid)

    updates = {}
    if 'sex' in entry:
        updates['sex'] = entry['sex']
        sex = entry['sex']
    if 'notizen' in entry:
        updates['notes'] = entry['notizen']
    elif entry.get('notizen_anhaengen'):
        old = conn.execute("SELECT notes FROM person WHERE id=?", (pid,)).fetchone()[0]
        updates['notes'] = (old + '\n' if old else '') + entry['notizen_anhaengen']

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

    # Tod (nur wenn noch kein Todesereignis existiert)
    tod = entry.get('tod') or {}
    if isinstance(tod, dict) and (tod.get('datum') or tod.get('ort')):
        has = conn.execute("""SELECT 1 FROM event e JOIN event_participant ep
            ON ep.event_id=e.id WHERE ep.person_id=? AND e.event_type='death'""",
                           (pid,)).fetchone()
        if has:
            print(f"    ⚠ person_id={pid} hat bereits ein Todesereignis – 'tod' übersprungen")
        else:
            add_death(conn, pid, tod, place_cache, source)

    # Heirat(en)
    for h in heiraten(entry):
        if h.get('datum') or h.get('ort') or h.get('partner_id'):
            add_marriage(conn, pid, sex, h, place_cache, source, refs, verbose)

    # Beziehungen
    process_beziehungen(conn, pid, sex,
                        entry.get('beziehungen', []), verbose, refs)


# ──────────────────────────────────────────────────────────────
# Validierung
# ──────────────────────────────────────────────────────────────

def validate(conn, entry, idx, known_refs=None):
    """Prüft einen Eintrag. known_refs: Kurznamen, die in früheren Einträgen
    per "ref" definiert wurden (wird hier fortgeschrieben)."""
    errs = []
    known_refs = known_refs if known_refs is not None else set()

    def check_person(v, what):
        if is_ref(v):
            if v[1:] not in known_refs:
                errs.append(f"  [{idx}] {what}={v}: Kurzname nicht (vorher) definiert")
        elif not exists(conn, 'person', v):
            errs.append(f"  [{idx}] {what}={v} nicht in DB")

    action = entry.get('action')
    if action not in ('add', 'update'):
        errs.append(f"  [{idx}] 'action' muss 'add' oder 'update' sein "
                    f"(gefunden: {action!r})")
        return errs

    if action == 'update':
        pid = entry.get('person_id')
        if not pid:
            errs.append(f"  [{idx}] 'update' benötigt 'person_id'")
        else:
            check_person(pid, 'person_id')

    if action == 'add':
        if not entry.get('vorname') and not entry.get('nachname'):
            errs.append(f"  [{idx}] Mindestens 'vorname' oder 'nachname' "
                        f"erforderlich")
        sex = entry.get('sex')
        if sex and sex not in ('M', 'F', 'X'):
            errs.append(f"  [{idx}] 'sex' muss M, F oder X sein")
        ref = entry.get('ref')
        if ref:
            if ref in known_refs:
                errs.append(f"  [{idx}] ref '{ref}' doppelt vergeben")
            known_refs.add(ref)

    for h in heiraten(entry):
        if h.get('partner_id'):
            check_person(h['partner_id'], 'heirat.partner_id')
        if h.get('typ', 'married') not in ('married', 'partnership', 'unknown'):
            errs.append(f"  [{idx}] heirat.typ '{h.get('typ')}' ungültig")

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
        elif typ == 'kind_von':
            eltern = [e for e in (bez.get('eltern') or []) if e is not None]
            if not 1 <= len(eltern) <= 2:
                errs.append(f"  [{idx}] kind_von: 1–2 Eltern erwartet")
            for e in eltern:
                check_person(e, 'kind_von.eltern')
            rt = bez.get('relation_type', 'biological')
            if rt not in ('biological','adoptive','step','foster'):
                errs.append(f"  [{idx}] relation_type '{rt}' ungültig")
        elif typ == 'elternteil_von':
            cid = bez.get('child_id')
            if not cid: errs.append(f"  [{idx}] elternteil_von: 'child_id' fehlt")
            else: check_person(cid, 'child_id')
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


def possible_duplicate(conn, entry):
    """Warnung (kein Fehler): gleiche Vor-/Nachname-Kombination existiert schon
    (Geburtsjahr ±2 oder unbekannt)."""
    vn = (entry.get('vorname') or '').split()
    names = [n for n in (entry.get('nachname'), entry.get('geburtsname')) if n]
    if not vn or not names: return []
    by = parse_date((entry.get('geburt') or {}).get('datum') or '')[0]
    q = f"""
        SELECT DISTINCT p.id, p.birth_year FROM person p
        JOIN person_name g ON g.person_id=p.id AND g.name_part='given'
        JOIN name gn ON gn.id=g.name_id
        JOIN person_name f ON f.person_id=p.id AND f.name_part IN ('family','birth_name')
        JOIN name fn ON fn.id=f.name_id
        WHERE gn.value=? AND fn.value IN ({','.join('?'*len(names))})"""
    rows = conn.execute(q, [vn[0]] + names).fetchall()
    return [(pid, y) for pid, y in rows if not by or not y or abs(y - by) <= 2]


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
    known = set()
    for i, e in enumerate(entries, 1):
        all_errors.extend(validate(conn, e, i, known))
        if e.get('action') == 'add':
            for pid, y in possible_duplicate(conn, e):
                print(f"  ⚠ [{i}] {e.get('vorname')} {e.get('nachname')}: "
                      f"mögliche Dublette {short(conn, pid)}")
    if all_errors:
        print(f"  {len(all_errors)} Fehler:\n")
        for err in all_errors: print(err)
        print("\nAbbruch – JSON korrigieren und erneut versuchen.")
        conn.close(); sys.exit(1)
    print(f"  ✓ Alle {len(entries)} Einträge valide\n")

    # Phase 2: Import
    print("── Phase 2: Import ──")
    n_add = n_upd = n_err = 0
    refs = {}
    for i, entry in enumerate(entries, 1):
        action = entry.get('action')
        label  = f"{entry.get('vorname','')} {entry.get('nachname','')}".strip() \
                 or f"Eintrag {i}"
        try:
            if action == 'add':
                pid = do_add(conn, entry, pc, nc, args.dry_run, args.verbose, refs)
                if not args.dry_run:
                    print(f"  ✓ ADD  {label} → person_id={pid}")
                n_add += 1
            elif action == 'update':
                do_update(conn, entry, pc, nc, args.dry_run, args.verbose, refs)
                if not args.dry_run:
                    print(f"  ✓ UPD  person_id={entry['person_id']}  {label}")
                n_upd += 1
        except Exception as e:
            # alles oder nichts: ein Fehler verwirft den gesamten Lauf
            print(f"  ✗ FEHLER Eintrag {i} ({label}): {e}")
            print("  → Abbruch, alle Änderungen dieses Laufs verworfen.")
            conn.rollback()
            conn.close()
            sys.exit(1)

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
