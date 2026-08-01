#!/usr/bin/env python3
"""
gedcom_export.py
================
Exportiert die Genealogie-SQLite-Datenbank als GEDCOM 5.5.1-Datei.
GEDCOM ist das Standard-Austauschformat für Genealogie-Software und
wird von FamilySearch, Ancestry, Gramps, MacFamilyTree u.v.a. unterstützt.

Datenschutz: Lebende Personen werden automatisch anonymisiert –
Namen und Daten werden durch "Living" ersetzt, die Familienstruktur
bleibt jedoch erhalten.

Verwendung:
  python3 gedcom_export.py --db genealogie.db --out export.ged
  python3 gedcom_export.py --db genealogie.db --out export.ged --include-living
  python3 gedcom_export.py --db genealogie.db --out export.ged --cutoff 1930
  python3 gedcom_export.py --db genealogie.db --out export.ged --verbose

Upload zu FamilySearch:
  1. familysearch.org öffnen und einloggen
  2. Stammbaum → Importieren → GEDCOM-Datei hochladen
  3. Duplikate werden automatisch erkannt
"""

import argparse
import math
import sqlite3
import sys
from datetime import date
from pathlib import Path

# GEDCOM-Monatsnamen (Englisch, dreistellig – Standard)
MONTHS = ['JAN', 'FEB', 'MAR', 'APR', 'MAY', 'JUN',
          'JUL', 'AUG', 'SEP', 'OCT', 'NOV', 'DEC']

# Ab dieser Kekule-Generation (0 = Proband, 4 = Ururgroßeltern) gilt eine
# Person unabhängig vom (fehlenden) Geburtsjahr als nicht mehr lebend.
# Begründung: selbst im extremsten Fall (nur 15 Jahre Generationsabstand,
# über vier Generationen hinweg) läge die Geburt >= 60 Jahre vor der des
# Probanden – bei einer Ahnenforschungs-DB mit i.d.R. deutlich größerem
# Generationsabstand real eher 100+ Jahre. Behebt den Hauptfall, in dem
# `find_living()` fehlendes Geburtsjahr faelschlich als "vermutlich noch
# am Leben" statt als "historisch, nur nicht exakt datiert" interpretiert.
MIN_LIVING_GENERATION = 4

# confidence → GEDCOM Datums-Präfix
CONF_PREFIX = {
    'exact':     '',
    'ca':        'ABT ',   # About
    'estimated': 'EST ',   # Estimated
    'unknown':   'BEF ',   # Before (konservativ)
}


# ──────────────────────────────────────────────────────────────
# Hilfsfunktionen
# ──────────────────────────────────────────────────────────────

def fmt_date(year, month, day, confidence='exact'):
    """Formatiert ein Datum nach GEDCOM 5.5.1."""
    if not year:
        return None
    prefix = CONF_PREFIX.get(confidence, '')
    parts = []
    if day and month:
        parts.append(f"{int(day):02d}")
    if month:
        parts.append(MONTHS[int(month) - 1])
    parts.append(str(int(year)))
    return prefix + ' '.join(parts)


def ged_line(level, tag, value=None):
    """Erzeugt eine GEDCOM-Zeile."""
    if value is None:
        return f"{level} {tag}"
    # Lange Werte umbrechen (GEDCOM max. 255 Zeichen pro Zeile)
    value = str(value)
    if len(value) <= 240:
        return f"{level} {tag} {value}"
    # Aufteilen mit CONT-Tag
    lines = [f"{level} {tag} {value[:240]}"]
    remainder = value[240:]
    while remainder:
        lines.append(f"{level + 1} CONT {remainder[:240]}")
        remainder = remainder[240:]
    return '\n'.join(lines)


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


# ──────────────────────────────────────────────────────────────
# Personen-Daten aus DB lesen
# ──────────────────────────────────────────────────────────────

def load_all_persons(conn):
    """Lädt alle Personen mit Namen, Geburt, Tod."""
    persons = {}

    rows = conn.execute("""
        SELECT p.id, p.sex, p.birth_year, p.birth_month, p.birth_day,
               p.confidence, p.notes,
               pl.historical_name AS birth_place
        FROM person p
        LEFT JOIN place pl ON pl.id = p.birth_place_id
    """).fetchall()

    for r in rows:
        pid = r['id']

        # Namen sammeln
        names = conn.execute("""
            SELECT n.value, pn.name_part, pn.valid_from, pn.valid_until
            FROM person_name pn
            JOIN name n ON n.id = pn.name_id
            WHERE pn.person_id = ?
            ORDER BY pn.name_part,
                     COALESCE(pn.valid_from, 0)
        """, (pid,)).fetchall()

        # Geburtsname (birth_name oder ältester family-Name)
        given      = None
        birth_name = None
        curr_name  = None
        for n in names:
            if n['name_part'] == 'given' and given is None:
                given = n['value']
            if n['name_part'] == 'birth_name' and birth_name is None:
                birth_name = n['value']
            if n['name_part'] == 'family' and curr_name is None:
                curr_name = n['value']

        # Im GEDCOM: Geburtsname bevorzugen, sonst aktueller Name
        family_name = birth_name or curr_name

        # Todesevent
        death = conn.execute("""
            SELECT e.year, e.month, e.day, e.confidence,
                   pl.historical_name AS place
            FROM event_participant ep
            JOIN event e ON e.id = ep.event_id AND e.event_type = 'death'
            LEFT JOIN place pl ON pl.id = e.place_id
            WHERE ep.person_id = ? AND ep.role = 'deceased'
            LIMIT 1
        """, (pid,)).fetchone()

        # Alle Namens-Varianten (für NAME-Tags)
        all_names = [(n['value'], n['name_part'], n['valid_from'])
                     for n in names]

        persons[pid] = {
            'id':          pid,
            'sex':         r['sex'],
            'given':       given,
            'family_name': family_name,
            'all_names':   all_names,
            'birth_year':  r['birth_year'],
            'birth_month': r['birth_month'],
            'birth_day':   r['birth_day'],
            'birth_place': r['birth_place'],
            'birth_conf':  r['confidence'],
            'death':       dict(death) if death else None,
            'notes':       r['notes'],
        }

    return persons


def load_all_families(conn):
    """Lädt alle Familien mit Kindern und Heiratsevent."""
    families = {}

    fams = conn.execute("""
        SELECT f.id, f.parent_1_id, f.parent_2_id, f.union_type
        FROM family f
    """).fetchall()

    for f in fams:
        fid = f['id']

        # Heirat
        marriage = conn.execute("""
            SELECT e.year, e.month, e.day, e.confidence,
                   pl.historical_name AS place
            FROM family_event fe
            JOIN event e ON e.id = fe.event_id AND e.event_type = 'marriage'
            LEFT JOIN place pl ON pl.id = e.place_id
            WHERE fe.family_id = ?
            LIMIT 1
        """, (fid,)).fetchone()

        # Kinder (nach Geburtsjahr sortiert)
        children = conn.execute("""
            SELECT fc.child_id, p.birth_year, p.birth_month, p.birth_day
            FROM family_child fc
            JOIN person p ON p.id = fc.child_id
            WHERE fc.family_id = ?
            ORDER BY p.birth_year, p.birth_month, p.birth_day
        """, (fid,)).fetchall()

        families[fid] = {
            'id':         fid,
            'parent_1':   f['parent_1_id'],
            'parent_2':   f['parent_2_id'],
            'union_type': f['union_type'],
            'marriage':   dict(marriage) if marriage else None,
            'children':   [c['child_id'] for c in children],
        }

    return families


def load_kekule_generations(conn):
    """
    Liefert je Person die flachste (kleinste) Kekule-Generation, in der sie
    in irgendeiner Ahnentafel vorkommt (0 = Proband, 1 = Eltern, ...).
    Kommt eine Person in mehreren Ahnentafeln vor, zählt die flachste
    Generation – das ist die konservativste (am ehesten "noch lebend")
    Annahme.
    """
    gens = {}
    rows = conn.execute("SELECT person_id, kekule_nr FROM ahnentafel_entry").fetchall()
    for r in rows:
        if r['kekule_nr'] <= 0:
            continue
        gen = int(math.log2(r['kekule_nr']))
        if r['person_id'] not in gens or gen < gens[r['person_id']]:
            gens[r['person_id']] = gen
    return gens


def find_living(persons, cutoff_year, has_death, kekule_gen=None):
    """
    Bestimmt welche Personen als 'lebend' behandelt werden.

    Eine Person gilt als lebend wenn:
    - Kein Todesevent vorhanden UND
    - Geburtsjahr >= cutoff_year ODER Geburtsjahr unbekannt UND
    - nicht ab MIN_LIVING_GENERATION in der Ahnentafel vertreten (siehe dort)

    Der dritte Punkt korrigiert einen Bug: fehlendes Geburtsjahr wurde bisher
    faktisch wie "vermutlich noch am Leben" behandelt, obwohl es bei einer
    Ahnenforschungs-DB meist genau das Gegenteil bedeutet – ein historischer
    Vorfahre, dessen genaues Geburtsjahr nur nicht überliefert ist. Ist die
    Person über kekule_gen als Vorfahre ab MIN_LIVING_GENERATION identifiziert,
    kann sie unabhängig vom Geburtsjahr nicht mehr leben.
    """
    kekule_gen = kekule_gen or {}
    living = set()
    for pid, p in persons.items():
        if pid in has_death:
            continue  # Hat Todesevent → eindeutig verstorben
        gen = kekule_gen.get(pid)
        if gen is not None and gen >= MIN_LIVING_GENERATION:
            continue  # Eindeutig historischer Vorfahre laut Ahnentafel
        by = p['birth_year']
        if by is not None and by < cutoff_year:
            continue  # Zu alt um lebend zu sein
        living.add(pid)
    return living


# ──────────────────────────────────────────────────────────────
# GEDCOM generieren
# ──────────────────────────────────────────────────────────────

def write_gedcom(conn, out_path, include_living, cutoff_year, verbose):
    """Hauptfunktion: liest DB und schreibt GEDCOM-Datei."""

    print("Lese Datenbank …")
    persons  = load_all_persons(conn)
    families = load_all_families(conn)

    # Personen mit Todesevent
    has_death = {r[0] for r in conn.execute("""
        SELECT DISTINCT ep.person_id FROM event_participant ep
        JOIN event e ON e.id=ep.event_id AND e.event_type='death'
        WHERE ep.role='deceased'
    """).fetchall()}
    kekule_gen = load_kekule_generations(conn)

    living = set() if include_living else \
             find_living(persons, cutoff_year, has_death, kekule_gen)

    print(f"  {len(persons)} Personen, {len(families)} Familien")
    print(f"  {len(living)} Personen werden als 'Living' anonymisiert")
    if include_living:
        print("  (--include-living: keine Anonymisierung)")

    lines = []

    # ── GEDCOM Header ─────────────────────────────────────────
    today = date.today()
    lines += [
        "0 HEAD",
        "1 SOUR genealogie.db",
        "2 VERS 1.0",
        "2 NAME Genealogie SQLite Export",
        "1 DEST FamilySearch",
        "1 DATE " + today.strftime("%d %b %Y").upper(),
        "1 CHAR UTF-8",
        "1 GEDC",
        "2 VERS 5.5.1",
        "2 FORM LINEAGE-LINKED",
        "1 LANG German",
        f"1 NOTE Exportiert aus genealogie.db am {today.isoformat()}",
        f"2 CONT {len(persons)} Personen, {len(families)} Familien",
        f"2 CONT {len(living)} lebende Personen anonymisiert (Privacy)",
    ]

    # ── Personen (INDI-Records) ────────────────────────────────
    n_living = n_persons = 0
    for pid, p in sorted(persons.items()):
        is_living = pid in living
        n_persons += 1
        if is_living:
            n_living += 1

        lines.append(f"0 @I{pid}@ INDI")

        if is_living:
            # Anonymisiert: nur "Living" als Namen
            lines.append("1 NAME Living /Living/")
            lines.append("1 RESN PRIVACY")
        else:
            # Primärer Name im GEDCOM-Format: Vorname /Nachname/
            given  = p['given']       or ''
            family = p['family_name'] or ''
            name_str = f"{given} /{family}/" if family else given
            lines.append(ged_line(1, 'NAME', name_str.strip()))

            if given:
                lines.append(ged_line(2, 'GIVN', given))
            if family:
                lines.append(ged_line(2, 'SURN', family))

            # Weitere Namens-Varianten (z.B. Geburtsname)
            birth_names = [(v, pt, vf) for v, pt, vf in p['all_names']
                           if pt == 'birth_name']
            for val, _, _ in birth_names:
                lines.append(ged_line(1, 'NAME', f"{given} /{val}/"))
                lines.append("2 TYPE BIRTH")
                lines.append(ged_line(2, 'SURN', val))

        # Geschlecht
        if p['sex'] == 'M':
            lines.append("1 SEX M")
        elif p['sex'] == 'F':
            lines.append("1 SEX F")

        if not is_living:
            # Geburt
            bd = fmt_date(p['birth_year'], p['birth_month'],
                          p['birth_day'], p['birth_conf'])
            if bd or p['birth_place']:
                lines.append("1 BIRT")
                if bd:
                    lines.append(ged_line(2, 'DATE', bd))
                if p['birth_place']:
                    lines.append(ged_line(2, 'PLAC', p['birth_place']))

            # Tod
            if p['death']:
                d = p['death']
                dd = fmt_date(d.get('year'), d.get('month'),
                              d.get('day'), d.get('confidence','exact'))
                lines.append("1 DEAT")
                if dd:
                    lines.append(ged_line(2, 'DATE', dd))
                if d.get('place'):
                    lines.append(ged_line(2, 'PLAC', d['place']))

            # Notizen
            if p['notes']:
                lines.append(ged_line(1, 'NOTE', p['notes']))

        if verbose and n_persons <= 5:
            status = 'LIVING' if is_living else 'OK'
            print(f"    @I{pid}@ {p['given']} {p['family_name']} [{status}]")

    # ── Familien (FAM-Records) ────────────────────────────────
    n_families = 0
    for fid, f in sorted(families.items()):
        lines.append(f"0 @F{fid}@ FAM")
        n_families += 1

        # Ehemann (parent_1)
        if f['parent_1']:
            lines.append(f"1 HUSB @I{f['parent_1']}@")
        # Ehefrau (parent_2)
        if f['parent_2']:
            lines.append(f"1 WIFE @I{f['parent_2']}@")

        # Kinder
        for child_id in f['children']:
            lines.append(f"1 CHIL @I{child_id}@")

        # Heirat
        m = f['marriage']
        if m:
            md = fmt_date(m.get('year'), m.get('month'),
                          m.get('day'), m.get('confidence','exact'))
            lines.append("1 MARR")
            if md:
                lines.append(ged_line(2, 'DATE', md))
            if m.get('place'):
                lines.append(ged_line(2, 'PLAC', m['place']))
        elif f['union_type'] == 'married':
            # Verheiratet aber Datum unbekannt
            lines.append("1 MARR")

    # ── GEDCOM Footer ─────────────────────────────────────────
    lines.append("0 TRLR")

    # ── Datei schreiben ───────────────────────────────────────
    content = '\n'.join(lines) + '\n'
    out_path.write_text(content, encoding='utf-8')

    size_kb = len(content.encode('utf-8')) / 1024
    print(f"\nGEDCOM geschrieben: {out_path}")
    print(f"  {n_persons} Personen-Records (INDI)")
    print(f"  {n_families} Familien-Records (FAM)")
    print(f"  {n_living} Personen anonymisiert (Living)")
    print(f"  Dateigröße: {size_kb:.1f} KB")
    print(f"  {len(lines)} Zeilen")


# ──────────────────────────────────────────────────────────────
# Validierung
# ──────────────────────────────────────────────────────────────

def validate_gedcom(path):
    """Einfache Plausibilitätsprüfung der erzeugten Datei."""
    print("\nValidierung …")
    lines = path.read_text(encoding='utf-8').splitlines()

    errors   = []
    warnings = []
    counts   = {'INDI': 0, 'FAM': 0, 'HEAD': 0, 'TRLR': 0}

    for i, line in enumerate(lines, 1):
        if not line.strip():
            continue
        parts = line.split(' ', 2)
        if len(parts) < 2:
            errors.append(f"Zeile {i}: Ungültiges Format: {line!r}")
            continue
        try:
            level = int(parts[0])
        except ValueError:
            errors.append(f"Zeile {i}: Level kein Integer: {parts[0]!r}")
            continue

        tag = parts[1]
        if tag == '@' and len(parts) > 2:
            # Referenz-Tag z.B. "@I1@ INDI"
            pass

        # Record-Typ zählen
        if level == 0 and len(parts) == 3:
            rec_type = parts[2]
            if rec_type in counts:
                counts[rec_type] += 1

        # Zeilenlänge
        if len(line.encode('utf-8')) > 255:
            warnings.append(f"Zeile {i}: Länge {len(line)} > 255 Zeichen")

    # Header und Footer prüfen
    if lines[0] != '0 HEAD':
        errors.append("Erste Zeile muss '0 HEAD' sein")
    if lines[-1] != '0 TRLR':
        errors.append("Letzte Zeile muss '0 TRLR' sein")

    print(f"  INDI-Records: {counts['INDI']}")
    print(f"  FAM-Records:  {counts['FAM']}")

    if warnings:
        print(f"  ⚠ {len(warnings)} Warnungen (Zeilenlänge)")
    if errors:
        for e in errors[:10]:
            print(f"  ✗ {e}")
        print(f"\n  {len(errors)} Fehler gefunden")
    else:
        print("  ✓ Keine Fehler – Datei ist valide")


# ──────────────────────────────────────────────────────────────
# Hauptprogramm
# ──────────────────────────────────────────────────────────────

def main():
    ap = argparse.ArgumentParser(
        description='Genealogie SQLite → GEDCOM 5.5.1 Export',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    ap.add_argument('--db',
                    default='genealogie.db',
                    help='SQLite-Datenbankdatei (Default: genealogie.db)')
    ap.add_argument('--out',
                    default='export.ged',
                    help='Ausgabedatei (Default: export.ged)')
    ap.add_argument('--include-living',
                    action='store_true',
                    help='Lebende Personen NICHT anonymisieren '
                         '(Datenschutz beachten!)')
    ap.add_argument('--cutoff',
                    type=int,
                    default=1920,
                    help='Geburtsjahr ab dem Personen als lebend gelten '
                         '(Default: 1920)')
    ap.add_argument('--validate',
                    action='store_true',
                    default=True,
                    help='GEDCOM nach Export validieren (Default: an)')
    ap.add_argument('--no-validate',
                    action='store_false',
                    dest='validate')
    ap.add_argument('--verbose',
                    action='store_true',
                    help='Detaillierte Ausgabe')
    args = ap.parse_args()

    db_path  = Path(args.db)
    out_path = Path(args.out)

    if not db_path.exists():
        sys.exit(f"Fehler: Datenbank nicht gefunden: {db_path}")

    print(f"DB:      {db_path}")
    print(f"Ausgabe: {out_path}")
    print(f"Cutoff:  Geburtsjahr < {args.cutoff} → historisch (nicht anonymisiert)")
    if args.include_living:
        print("⚠  --include-living: Alle Personen werden exportiert!")
    print()

    conn = connect(str(db_path))
    write_gedcom(conn, out_path, args.include_living,
                 args.cutoff, args.verbose)
    conn.close()

    if args.validate:
        validate_gedcom(out_path)

    print("\n✓ Fertig")
    print(f"\nNächste Schritte:")
    print(f"  1. familysearch.org öffnen und einloggen")
    print(f"  2. Stammbaum → Importieren → GEDCOM-Datei hochladen")
    print(f"  3. Datei wählen: {out_path.resolve()}")


if __name__ == '__main__':
    main()
