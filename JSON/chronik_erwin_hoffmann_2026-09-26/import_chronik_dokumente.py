"""Einmal-Import: 200 aufbereitete Seiten der Chronik Erwin Hoffmann + Transkript
als Dokumente, mit Personen-Verknüpfungen aus docs_plan.json.
Nutzt Helfer aus python/doc_import.py (Hash, Thumbnail, MIME)."""
import json, shutil, sqlite3, sys
from pathlib import Path

ROOT = Path(sys.argv[1])            # Genealogie-Ordner
DB = sys.argv[2]                    # zu beschreibende DB (Kopie)
PLAN = json.load(open(sys.argv[3], encoding='utf-8'))
sys.path.insert(0, str(ROOT / 'python'))
from doc_import import sha256_file, make_thumbnail, guess_mime

SRC = ROOT / 'toImport' / 'bearbeitet'
REL = Path('scans') / 'chronik_erwin_hoffmann'
DEST = ROOT / 'Documents' / REL
DEST.mkdir(parents=True, exist_ok=True)
QUELLE = ("Chronik Erwin Hoffmann (Schreibmaschinen-Typoskript mit eingeklebten Fotos, ca. 1980); "
          "fotografiert 26.09.2026 (Panasonic FZ2000), aufbereitet mit python/pagefix.py; "
          "Transkript: Transkript_Chronik_Erwin_Hoffmann.md")

conn = sqlite3.connect(DB)
conn.execute("PRAGMA foreign_keys = ON")
n_doc = n_link = 0


def insert(src, fname, doc_type, title, desc, notes, persons):
    global n_doc, n_link
    dest = DEST / fname
    h = sha256_file(src)
    if conn.execute("SELECT 1 FROM document WHERE file_hash=?", (h,)).fetchone():
        raise SystemExit(f"Bereits importiert: {src}")
    shutil.copy2(src, dest)
    if sha256_file(dest) != h:
        raise SystemExit(f"Kopie fehlerhaft: {dest}")
    cur = conn.execute("""INSERT INTO document (doc_type, title, description, date_year,
            file_path, file_hash, file_size, mime_type, thumbnail, source, confidence, notes)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (doc_type, title, desc, 1980, str(REL / fname), h, dest.stat().st_size,
         guess_mime(dest) if not fname.endswith('.md') else 'text/markdown',
         make_thumbnail(dest), QUELLE, 'ca', notes))
    did = cur.lastrowid
    n_doc += 1
    for pid, role in persons:
        conn.execute("""INSERT OR IGNORE INTO document_person
            (document_id, person_id, person_role, confidence) VALUES (?,?,?,'exact')""",
            (did, pid, role))
        n_link += 1
    return did


for p in PLAN:
    n = p['bild']
    typ = p['typ'] or ''
    if 167 <= n <= 170:
        dt = 'letter'
    elif 'Zeitung' in typ or 'Todesanzeige' in typ:
        dt = 'newspaper'
    else:
        dt = 'scan'
    title = f"Chronik Erwin Hoffmann, Bild {n:03d}" + (f" – {typ}" if typ else "")
    insert(SRC / f"Seite_{n:03d}.jpg", f"Chronik_EH_Bild_{n:03d}.jpg", dt, title[:200],
           p['description'], "Datum = ungefähre Entstehung des Typoskripts (jüngste Einträge 1980)",
           p['persons'])

insert(SRC / 'transkript.md', 'Transkript_Chronik_Erwin_Hoffmann.md', 'other',
       'Transkript der Chronik Erwin Hoffmann (Bilder 001–200)',
       'Wortgetreues Transkript aller 200 fotografierten Seiten mit Bildreferenzen; '
       'Zeitungsausschnitte nur Titel/Inhalt; Kurrentbrief 1915 eigene Lesung (Claude, 26.09.2026).',
       'Transkript erstellt 26.09.2026', [[4, 'author']])
conn.commit()
print(f"{n_doc} Dokumente, {n_link} Personen-Verknüpfungen")
print(conn.execute("pragma integrity_check").fetchone(), conn.execute("pragma foreign_key_check").fetchall()[:3])
conn.execute("pragma wal_checkpoint(TRUNCATE)")
conn.close()
