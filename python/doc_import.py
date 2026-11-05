#!/usr/bin/env python3
"""
doc_import.py – Dokumente in die Genealogie-Datenbank importieren
=================================================================

Verwendung:
  python doc_import.py import <datei> [Optionen]
  python doc_import.py verify  <datenbank>
  python doc_import.py list    <datenbank>
  python doc_import.py thumbs  <datenbank> [--docs-dir DIR] [--all] [--dry-run]

Beispiele:
  python doc_import.py import hochzeit.jpg \\
      --db genealogie.db \\
      --docs-dir ./docs \\
      --type photo \\
      --title "Hochzeit Erwin & Hedwig 1934" \\
      --date 1934-06-18 \\
      --person-id 4 --person-role subject \\
      --person-id 5 --person-role subject \\
      --event-id 10 --event-role photo \\
      --source "Privatarchiv Familie Hoffmann"

  python doc_import.py verify genealogie.db --docs-dir ./docs
  python doc_import.py list   genealogie.db
  python doc_import.py thumbs genealogie.db --docs-dir ./Documents
"""

import argparse
import hashlib
import io
import mimetypes
import os
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

# Pillow für Thumbnail – falls nicht vorhanden, Thumbnail überspringen
try:
    from PIL import Image, ImageOps
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

# PyMuPDF für PDF-Thumbnails (erste Seite) – optional, sonst PDFs überspringen
try:
    import pymupdf as fitz
    HAS_FITZ = True
except ImportError:
    try:
        import fitz
        HAS_FITZ = True
    except ImportError:
        HAS_FITZ = False


# ──────────────────────────────────────────────────────────────
#  Hilfsfunktionen
# ──────────────────────────────────────────────────────────────

def sha256_file(path: Path) -> str:
    """SHA-256 Hash einer Datei als Hex-String (64 Zeichen)."""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def _open_for_thumbnail(path: Path):
    """Bild öffnen; bei PDF die erste Seite über PyMuPDF rendern.
    Gibt ein PIL-Image zurück oder None, wenn das Format nicht unterstützt ist."""
    if path.suffix.lower() == '.pdf':
        if not HAS_FITZ:
            return None
        with fitz.open(path) as pdf:
            if pdf.page_count == 0:
                return None
            page = pdf[0]
            # ca. 400 px an der längsten Kante – reicht für ein 200-px-Thumbnail
            zoom = 400 / max(page.rect.width, page.rect.height, 1)
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            return Image.open(io.BytesIO(pix.tobytes('png')))
    return Image.open(path)


def _to_rgb(img):
    """Für JPEG speicherbar machen (05.11.2026): Transparenz (RGBA/LA/P) wird weiß
    hinterlegt, sonstige Modi (CMYK, 16 bit …) nach RGB gewandelt. Vorher schlug
    img.save(format='JPEG') bei RGBA-PNGs fehl und das Thumbnail fehlte stillschweigend.
    EXIF-Orientierung wird berücksichtigt (hochkant fotografierte Bilder)."""
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:
        pass
    if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
        img = img.convert('RGBA')
        bg = Image.new('RGB', img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        return bg
    if img.mode not in ('RGB', 'L'):
        return img.convert('RGB')
    return img


def make_thumbnail(path: Path, max_px: int = 200) -> bytes | None:
    """
    JPEG-Thumbnail ≤ 20 KB erstellen (Bilder sowie – mit PyMuPDF – PDFs).
    Gibt None zurück wenn Pillow fehlt oder das Format nicht unterstützt ist.
    """
    if not HAS_PIL:
        return None
    try:
        src = _open_for_thumbnail(path)
        if src is None:
            return None
        with src:
            img = _to_rgb(src)
            img.thumbnail((max_px, max_px), Image.LANCZOS)
            quality = 70
            while quality >= 20:
                buf = io.BytesIO()
                img.save(buf, format='JPEG', quality=quality,
                         optimize=True)
                if buf.tell() <= 20480:  # ≤ 20 KB
                    return buf.getvalue()
                quality -= 10
            # Letzter Versuch: auf 100px verkleinern
            img.thumbnail((100, 100), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format='JPEG', quality=20, optimize=True)
            data = buf.getvalue()
            return data if len(data) <= 20480 else None
    except Exception:
        return None


def guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    return mime or 'application/octet-stream'


def relative_dest(docs_dir: Path, subdir: str, filename: str) -> Path:
    """Zieldatei im docs/-Verzeichnis, relativ zu docs_dir."""
    return Path(subdir) / filename


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


# ──────────────────────────────────────────────────────────────
#  Befehle
# ──────────────────────────────────────────────────────────────

def cmd_import(args):
    src = Path(args.file)
    if not src.exists():
        sys.exit(f"Fehler: Datei nicht gefunden: {src}")

    docs_dir = Path(args.docs_dir)
    docs_dir.mkdir(parents=True, exist_ok=True)

    # Zielverzeichnis nach doc_type
    subdir_map = {
        'photo':       'photos',
        'certificate': 'certificates',
        'scan':        'scans',
        'id_card':     'ids',
        'letter':      'letters',
        'map':         'maps',
        'newspaper':   'newspapers',
        'other':       'other',
    }
    subdir   = subdir_map.get(args.type, 'other')
    dest_rel = relative_dest(docs_dir, subdir, src.name)
    dest_abs = docs_dir / dest_rel

    # Hash vor dem Kopieren
    print(f"  Berechne SHA-256 … ", end='', flush=True)
    file_hash = sha256_file(src)
    print(f"{file_hash[:16]}…")

    # Prüfe Duplikat
    conn = connect(args.db)
    existing = conn.execute(
        "SELECT id, title, file_path FROM document WHERE file_hash=?",
        (file_hash,)
    ).fetchone()
    if existing:
        print(f"  ⚠ Datei bereits importiert: "
              f"doc id={existing['id']} »{existing['title']}« "
              f"({existing['file_path']})")
        if not args.force:
            sys.exit("  Abbruch. Mit --force überschreiben (nur Metadaten).")

    # Thumbnail
    print(f"  Erstelle Thumbnail … ", end='', flush=True)
    thumbnail = make_thumbnail(src)
    if thumbnail:
        print(f"{len(thumbnail)} Bytes")
    else:
        print("übersprungen (kein Bild oder Pillow fehlt)")

    # Datei kopieren
    dest_abs.parent.mkdir(parents=True, exist_ok=True)
    if not dest_abs.exists() or args.force:
        shutil.copy2(src, dest_abs)
        print(f"  Kopiert → {dest_rel}")
    else:
        print(f"  Datei existiert bereits: {dest_rel}")

    # Datum parsen
    date_year = date_month = date_day = None
    if args.date:
        parts = args.date.split('-')
        date_year  = int(parts[0]) if len(parts) > 0 else None
        date_month = int(parts[1]) if len(parts) > 1 else None
        date_day   = int(parts[2]) if len(parts) > 2 else None

    mime = guess_mime(src)
    size = src.stat().st_size

    # Dokument einfügen oder aktualisieren
    try:
        if existing and args.force:
            conn.execute("""
                UPDATE document SET
                    doc_type=?, title=?, description=?,
                    date_year=?, date_month=?, date_day=?,
                    file_path=?, file_size=?, mime_type=?,
                    thumbnail=?, source=?, confidence=?, notes=?
                WHERE id=?
            """, (args.type, args.title, args.description,
                  date_year, date_month, date_day,
                  str(dest_rel), size, mime,
                  thumbnail, args.source,
                  args.confidence, args.notes,
                  existing['id']))
            doc_id = existing['id']
            print(f"  Dokument aktualisiert: id={doc_id}")
        else:
            cur = conn.execute("""
                INSERT INTO document
                  (doc_type, title, description,
                   date_year, date_month, date_day,
                   file_path, file_hash, file_size, mime_type,
                   thumbnail, source, confidence, notes)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (args.type, args.title, args.description,
                  date_year, date_month, date_day,
                  str(dest_rel), file_hash, size, mime,
                  thumbnail, args.source,
                  args.confidence, args.notes))
            doc_id = cur.lastrowid
            print(f"  Dokument angelegt: id={doc_id}")
    except sqlite3.IntegrityError as e:
        conn.close()
        sys.exit(f"  DB-Fehler: {e}")

    # Personen verknüpfen
    person_ids   = args.person_id   or []
    person_roles = args.person_role or []
    # person_role auffüllen falls weniger Rollen als Personen
    while len(person_roles) < len(person_ids):
        person_roles.append('subject')

    for pid, prole in zip(person_ids, person_roles):
        conn.execute("""
            INSERT OR IGNORE INTO document_person
              (document_id, person_id, person_role, confidence)
            VALUES (?,?,?,?)
        """, (doc_id, pid, prole, args.confidence))
        print(f"  → Person id={pid} [{prole}]")

    # Events verknüpfen
    event_ids   = args.event_id   or []
    event_roles = args.event_role or []
    while len(event_roles) < len(event_ids):
        event_roles.append('photo')

    for eid, erole in zip(event_ids, event_roles):
        conn.execute("""
            INSERT OR IGNORE INTO document_event
              (document_id, event_id, doc_role)
            VALUES (?,?,?)
        """, (doc_id, eid, erole))
        print(f"  → Event id={eid} [{erole}]")

    # Familien verknüpfen
    family_ids   = args.family_id   or []
    family_roles = args.family_role or []
    while len(family_roles) < len(family_ids):
        family_roles.append('photo')

    for fid, frole in zip(family_ids, family_roles):
        conn.execute("""
            INSERT OR IGNORE INTO document_family
              (document_id, family_id, doc_role)
            VALUES (?,?,?)
        """, (doc_id, fid, frole))
        print(f"  → Familie id={fid} [{frole}]")

    conn.commit()
    conn.close()
    print(f"\n✓ Import abgeschlossen – doc id={doc_id}")


def cmd_verify(args):
    """Alle Dokumente prüfen: Datei vorhanden? Hash korrekt?"""
    docs_dir = Path(args.docs_dir)
    conn = connect(args.db)
    rows = conn.execute(
        "SELECT id, title, file_path, file_hash, file_size FROM document"
    ).fetchall()
    conn.close()

    print(f"Prüfe {len(rows)} Dokument(e) …\n")
    ok = missing = changed = size_mismatch = 0

    for row in rows:
        abs_path = docs_dir / row['file_path']
        if not abs_path.exists():
            print(f"  ✗ FEHLT    id={row['id']} »{row['title']}«")
            print(f"             Pfad: {abs_path}")
            missing += 1
            continue

        actual_size = abs_path.stat().st_size
        if actual_size != row['file_size']:
            print(f"  ⚠ GRÖSSE   id={row['id']} »{row['title']}«")
            print(f"             Erwartet {row['file_size']} B, "
                  f"vorhanden {actual_size} B")
            size_mismatch += 1

        actual_hash = sha256_file(abs_path)
        if actual_hash != row['file_hash']:
            print(f"  ✗ GEÄNDERT id={row['id']} »{row['title']}«")
            print(f"             Datei wurde verändert oder ausgetauscht!")
            changed += 1
        else:
            print(f"  ✓ OK       id={row['id']} »{row['title']}«")
            ok += 1

    print(f"\nErgebnis: {ok} OK  |  "
          f"{missing} fehlen  |  "
          f"{changed} verändert  |  "
          f"{size_mismatch} Größe abweichend")
    if missing + changed > 0:
        sys.exit(1)


def cmd_list(args):
    """Alle Dokumente tabellarisch auflisten."""
    conn = connect(args.db)
    rows = conn.execute("""
        SELECT d.id, d.doc_type, d.title,
               d.date_year, d.date_month, d.date_day,
               d.mime_type, d.file_size, d.file_path,
               COUNT(DISTINCT dp.person_id)  AS n_persons,
               COUNT(DISTINCT de.event_id)   AS n_events,
               COUNT(DISTINCT df.family_id)  AS n_families
        FROM document d
        LEFT JOIN document_person dp ON dp.document_id = d.id
        LEFT JOIN document_event  de ON de.document_id = d.id
        LEFT JOIN document_family df ON df.document_id = d.id
        GROUP BY d.id
        ORDER BY d.date_year, d.id
    """).fetchall()
    conn.close()

    if not rows:
        print("Keine Dokumente in der Datenbank.")
        return

    print(f"{'ID':>4}  {'Typ':12}  {'Jahr':>5}  "
          f"{'Größe':>8}  {'P':>2} {'E':>2} {'F':>2}  Titel")
    print("─" * 72)
    for r in rows:
        datum = str(r['date_year']) if r['date_year'] else '?'
        size  = f"{r['file_size'] // 1024} KB" if r['file_size'] else '?'
        print(f"{r['id']:>4}  {r['doc_type']:12}  {datum:>5}  "
              f"{size:>8}  {r['n_persons']:>2} "
              f"{r['n_events']:>2} {r['n_families']:>2}  "
              f"{r['title'][:40]}")


# ──────────────────────────────────────────────────────────────
#  CLI
# ──────────────────────────────────────────────────────────────

def cmd_thumbs(args):
    """Fehlende Thumbnails nachträglich erzeugen (mit --all: alle neu)."""
    if not HAS_PIL:
        sys.exit("Fehler: Pillow fehlt – pip install pillow")
    if not HAS_FITZ:
        print("Hinweis: PyMuPDF fehlt – PDFs werden übersprungen (pip install pymupdf)\n")
    docs_dir = Path(args.docs_dir)
    conn = connect(args.db)
    where = "" if args.all else "WHERE thumbnail IS NULL"
    rows = conn.execute(
        f"SELECT id, title, file_path, mime_type FROM document {where} ORDER BY id"
    ).fetchall()
    print(f"{len(rows)} Dokument(e) zu bearbeiten"
          f"{' (Probelauf, keine Änderung)' if args.dry_run else ''} …\n")
    ok = skipped = failed = 0
    for r in rows:
        mime = r['mime_type'] or ''
        if not (mime.startswith('image/') or mime == 'application/pdf'):
            print(f"  – TYP      id={r['id']} »{r['title']}« ({mime or '?'}) übersprungen")
            skipped += 1
            continue
        path = docs_dir / (r['file_path'] or '')
        if not r['file_path'] or not path.exists():
            print(f"  ✗ FEHLT    id={r['id']} »{r['title']}«  Pfad: {path}")
            failed += 1
            continue
        thumb = make_thumbnail(path)
        if thumb is None:
            print(f"  ✗ FEHLER   id={r['id']} »{r['title']}« – kein Thumbnail erzeugbar")
            failed += 1
            continue
        if not args.dry_run:
            conn.execute("UPDATE document SET thumbnail=? WHERE id=?", (thumb, r['id']))
        print(f"  ✓ OK       id={r['id']} »{r['title']}« ({len(thumb)} Bytes)")
        ok += 1
    if not args.dry_run:
        conn.commit()
    conn.close()
    print(f"\nErgebnis: {ok} erzeugt  |  {skipped} übersprungen  |  {failed} fehlgeschlagen")


def main():
    p = argparse.ArgumentParser(
        description='Dokumente in die Genealogie-DB importieren',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    sub = p.add_subparsers(dest='cmd', required=True)

    # ── import ──
    pi = sub.add_parser('import', help='Dokument importieren')
    pi.add_argument('file',          help='Quelldatei')
    pi.add_argument('--db',          default='genealogie.db',
                    help='SQLite-Datenbankdatei (Default: genealogie.db)')
    pi.add_argument('--docs-dir',    default='./docs',
                    help='Basisverzeichnis für Dokumentdateien (Default: ./docs)')
    pi.add_argument('--type',        default='photo',
                    choices=['photo','certificate','scan',
                             'id_card','letter','map','newspaper','other'],
                    help='Dokumenttyp')
    pi.add_argument('--title',       required=True, help='Titel')
    pi.add_argument('--description', default=None,  help='Beschreibung')
    pi.add_argument('--date',        default=None,
                    help='Datum YYYY, YYYY-MM oder YYYY-MM-DD')
    pi.add_argument('--source',      default=None,
                    help='Herkunft/Archivangabe')
    pi.add_argument('--confidence',  default='exact',
                    choices=['exact','ca','estimated','unknown'])
    pi.add_argument('--notes',       default=None)
    pi.add_argument('--person-id',   type=int, action='append',
                    help='Person-ID (wiederholbar)')
    pi.add_argument('--person-role', action='append',
                    choices=['subject','mentioned','author','visible'],
                    help='Rolle der Person (wiederholbar, parallel zu --person-id)')
    pi.add_argument('--event-id',    type=int, action='append',
                    help='Event-ID (wiederholbar)')
    pi.add_argument('--event-role',  action='append',
                    choices=['primary_source','photo','secondary'],
                    help='Rolle im Event (wiederholbar)')
    pi.add_argument('--family-id',   type=int, action='append',
                    help='Familien-ID (wiederholbar)')
    pi.add_argument('--family-role', action='append',
                    choices=['primary_source','photo','secondary'])
    pi.add_argument('--force',       action='store_true',
                    help='Überschreibe vorhandenen Eintrag (gleicher Hash)')

    # ── verify ──
    pv = sub.add_parser('verify', help='Dateiintegrität prüfen')
    pv.add_argument('db',          help='SQLite-Datenbankdatei')
    pv.add_argument('--docs-dir',  default='./docs')

    # ── list ──
    pl = sub.add_parser('list', help='Dokumente auflisten')
    pl.add_argument('db', help='SQLite-Datenbankdatei')

    # ── thumbs ──
    pt = sub.add_parser('thumbs', help='Fehlende Thumbnails nachträglich erzeugen')
    pt.add_argument('db',         help='SQLite-Datenbankdatei')
    pt.add_argument('--docs-dir', default='./docs')
    pt.add_argument('--all',      action='store_true',
                    help='Alle Thumbnails neu erzeugen, nicht nur fehlende')
    pt.add_argument('--dry-run',  action='store_true',
                    help='Nur anzeigen, nichts in die Datenbank schreiben')

    args = p.parse_args()

    if args.cmd == 'import':
        cmd_import(args)
    elif args.cmd == 'verify':
        cmd_verify(args)
    elif args.cmd == 'list':
        cmd_list(args)
    elif args.cmd == 'thumbs':
        cmd_thumbs(args)


if __name__ == '__main__':
    main()
