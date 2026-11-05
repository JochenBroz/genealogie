# Genealogie – Web-App und Skripte
## Technische Projektdokumentation

*Stand: 05.11.2026*

---

## 0. Welche Doku wofür?

| Datei | Inhalt | Ort |
|---|---|---|
| `GENEALOGIE_PROJEKT.md` | **Forschungsprotokoll:** Personen-/Familien-/Dokument-IDs, Quellen, offene Forschungsfragen, Änderungsverlauf der Daten | claude.ai-Projekt |
| `GENEALOGIE_WEBAPP.md` (diese Datei) | **Technik im Überblick:** App, Skripte, Abhängigkeiten, Arbeitsabläufe, Fallstricke | Genealogie-Ordner (Git) + claude.ai-Projekt |
| `ANFORDERUNGEN.md` | **Anforderungen und Entscheidungslog** (A–F, Backlog), maßgeblich für das *Warum* | Genealogie-Ordner (Git) |
| `python/CLAUDE.md` | **Code-Leitfaden** für Claude Code (Datenmodell, Konventionen, Doppelungen im Code) | Genealogie-Ordner (Git) |

Änderungen an dieser Datei im Genealogie-Ordner vornehmen, committen und danach ins Projekt hochladen.

---

## 1. Umgebung

**Projektordner:** `/Users/broz/Library/Mobile Documents/com~apple~CloudDocs/Genealogie` (iCloud)
**Git:** `github.com/JochenBroz/genealogie` (privat). Versioniert werden Code, Schema, JSON-Importe und die Doku; Datenbank, Backups und `Documents/` nicht (`.gitignore`). Gepusht wird von Jochen selbst.
**Bestand (05.11.2026):** 903 Personen, 436 Familien, 1110 Ereignisse, 291 Dokumente

### Abhängigkeiten
Kein `requirements.txt` – bei Bedarf einzeln installieren, **im selben Python, mit dem die App/Skripte laufen**:
```bash
pip install flask      # app.py (Pflicht)
pip install pillow     # Thumbnails in doc_import.py (optional)
pip install pymupdf    # PDF-Thumbnails (erste Seite) in doc_import.py (optional, seit 05.11.2026)
```
Fehlen Pillow oder PyMuPDF, werden Thumbnails bzw. PDF-Thumbnails stillschweigend übersprungen.

### Start der Web-App
Immer aus dem Genealogie-Ordner heraus (alle Pfade sind relativ):
```bash
python3 python/app.py --db genealogie.db --docs Documents --proband 1
# http://127.0.0.1:5000   (weitere Optionen: --port, --host)
```

### Backup
```bash
./backups/backup_genealogie.sh     # .backup-API, behält die neuesten 30
```
Vor jeder schreibenden Aktion auf die DB (Importe, SQL-Korrekturen, `thumbs`) ausführen.

---

## 2. Oberfläche (`python/app.py`)

Dreiteiliges Layout: **Suche** (Name/Ort) und **Ansicht** links, **Stammdatenblatt** rechts.

### Ansichten links
- **Ahnenfächer** – voller Kreis, Kekule-Bitposition = fester Winkel, Generationstiefe per Regler.
- **Ahnenkarte** – Leaflet/OSM, ein Punkt je Geburts- bzw. Sterbeort der Ahnen (Umschalter „Basis“), Größe nach Anzahl, Sepia-Verlauf nach Generation. Klick auf einen Punkt öffnet den **Ahnenkreis** (Ringe je Generation).
- Beide zeigen nur die **Ahnen des Fächer-Probanden**; Proband per Eingabe oder „Pull“ aus der geöffneten Person.

### Stammdatenblatt
Eltern, Geschwister, Familien/Kinder, Personendaten, Bearbeiten-Formular, „+ Neue Person/Familie/Elternteil“ – Struktur­änderungen lösen automatisch einen Kekule-Rebuild aus.

**Quellen & Dokumente** – je Dokument eine Karte mit:
- **Vorschaubild** (48 px, Thumbnail aus der DB; sonst Platzhalter „PDF“/„TXT“/„BILD“). Klick öffnet das Dokument.
- **Dokument-ID** als Badge „Dok 285“ (Präfix grenzt bewusst von Personen-IDs ab).
- **„öffnen“** – Originaldatei über `/docs/<pfad>`.
- **„👥 n ▸“** – weitere mit dem Dokument verknüpfte Personen (ohne Rolle `author`, ohne die Person selbst). Klappt eine Liste auf, sortiert nach „betroffen“ (`subject`) vor „erwähnt“ (`mentioned`), dann Geburtsjahr. Immer nur eine Liste offen.
  - Markierung im gerade offenen Bild: **◉** hervorgehoben (Ahne), **◌** Geisterpunkt (nur Karte), **○** nicht darstellbar (kein Ahne des Probanden / außerhalb der Generationstiefe / kein Ort mit Koordinaten).
  - Klick auf einen Namen springt zur Person, scrollt dort zum selben Dokument, lässt es kurz aufblinken und öffnet dessen Liste.

### Highlighting-Regeln (seit 05.11.2026, C-012)
| Fall | Darstellung |
|---|---|
| Maus über einer Person (Stammblatt, Fächer, Ahnenkreis) | **Orange** (`#FFB800`/`#FF8800`) im Fächer, Ahnenkreis-Segment und Kartenpunkt; Karte wird nicht abgeblendet |
| Personenmenge (aufgeklappte Dokumentliste) | Orange; auf der Karte treten alle übrigen Orte zurück |
| Person ist kein Ahne, hat aber einen Ort | **Geisterpunkt:** orange gestrichelte Kontur, nur während des Highlightings (an einem Ahnen-Punkt als dessen Kontur, sonst eigener Punkt mit Tooltip) |
| Geöffnete Person | **Blau:** pulsierender Marker auf der Karte, Rahmen der Personenfelder im Stammblatt |

Für Tests in der Browser-Konsole: `setHighlightSet([2, 3, 7])` bzw. `setHighlightSet([])`.

### API-Endpunkte
| Endpunkt | Zweck |
|---|---|
| `GET /` | Single-Page-App |
| `GET /api/search?q=` | Personensuche (Name/Ort) |
| `GET /api/person/<id>` | Stammdaten; je Dokument zusätzlich `others`, `mime_type`, `has_thumb` |
| `GET /api/faecher/<id>?gen=` | Ahnen für den Fächer |
| `GET /api/karte/<id>` | Ahnen mit Geburts-/Sterbeort-Koordinaten; zusätzlich `others` = alle Nicht-Ahnen mit Koordinaten (für Geisterpunkte) |
| `GET /api/thumb/<doc_id>` | Dokument-Thumbnail (JPEG) aus der DB, 404 wenn keins |
| `GET /docs/<pfad>` | Originaldokument aus `Documents/` |
| `GET /api/places?q=`, `/api/persons?q=`, `/api/families?q=` | Autocomplete im Formular |
| `POST /api/person` | Person anlegen (JSON wie `person_add.py`) |
| `PUT /api/person/<id>` | Person bearbeiten (nur einfache Attribute) |

`app-2.py` ist die ältere Mehrseiten-Fassung und nur noch Referenz.

---

## 3. Skripte (`python/`)

| Skript | Zweck |
|---|---|
| `person_add.py` (v3) | Personen per JSON anlegen/aktualisieren, zweiphasig (erst alles prüfen, dann schreiben), `--dry-run`. Seit v3: Referenzen innerhalb einer Datei (`"ref"`/`"@x"`), `kind_von`, Mehrfachehen, `quelle`. |
| `doc_import.py` | Dokumente importieren (`import`), Integrität prüfen (`verify`), auflisten (`list`), **Thumbnails nachtragen (`thumbs`)** |
| `rebuild_kekule.py` | Kekule-Nummern neu berechnen, Diff-Report, `--dry-run` |
| `gedcom_export.py` | GEDCOM-Export, lebende Personen anonymisiert |
| `geocode_places.py` | Koordinaten über Nominatim, Umkreis-Bias, `--manual` |
| `pagefix.py` | Abfotografierte Seiten aufbereiten (Entzerren, Weißabgleich, Finger entfernen) |
| `import_ahnen.py` | Ursprünglicher Bulk-Import der Ahnentafel (historisch) |

### Thumbnails (`doc_import.py thumbs`, seit 05.11.2026)
```bash
python3 python/doc_import.py thumbs genealogie.db --docs-dir Documents             # fehlende erzeugen
python3 python/doc_import.py thumbs genealogie.db --docs-dir Documents --dry-run   # nur anzeigen
python3 python/doc_import.py thumbs genealogie.db --docs-dir Documents --all       # alle neu
```
JPEG ≤ 20 KB, max. 200 px. Bilder mit Transparenz werden weiß hinterlegt, EXIF-Drehung wird berücksichtigt, PDFs über die erste Seite (PyMuPDF). Text-Dokumente (z. B. Markdown-Transkript) werden übersprungen. Beim normalen `import` entsteht das Thumbnail automatisch.

**Wichtig:** `--docs-dir` immer angeben – der Default ist `./docs`, der echte Ordner heißt `Documents`.

---

## 4. Arbeitsablauf bei Änderungen an App oder Skripten

1. Vorschläge machen, Variante abstimmen – erst dann umsetzen.
2. Prüfen: `python3 -m py_compile …`, eingebettetes JavaScript mit `node --check`, Test gegen eine **Kopie** der DB.
3. `ANFORDERUNGEN.md` im selben Zug ergänzen (neuer bzw. erweiterter Eintrag).
4. Jochen prüft im Browser, dann `git add … && git commit -m "…" && git push`.

---

## 5. Fallstricke

1. **SQLite auf iCloud/FUSE:** In Claudes Remote-Shell auf dem Mac schlägt jeder SQLite-Zugriff direkt auf `genealogie.db` mit `disk I/O error` fehl (fehlendes Locking auf dem Mount) – auch Lesezugriffe. Lesen/Testen dort nur über eine Kopie (`cp` nach `/tmp`). **Schreiben auf die echte DB** (Importe, `thumbs`) deshalb im Terminal auf dem Mac ausführen. Nach einem fehlgeschlagenen Versuch kann eine leere `genealogie.db-wal`/`-shm` zurückbleiben – harmlos.
2. **Git aus Claudes Remote-Shell:** Dort dürfen keine Dateien gelöscht werden, Git hinterlässt dann `.lock`-Dateien; das Remote läuft zudem über SSH. Commit/Push daher im Terminal auf dem Mac.
3. **Falsches Python:** `pymupdf`/`pillow` müssen im Python installiert sein, das die Skripte ausführt (`python3 -m pip install …`).
4. **Projektdokumente aus claude.ai kopieren:** Kopieren aus der Vorschau verliert die Markdown-Formatierung (Überschriften, Tabellen, `*`). Maßgebliche Fassungen technischer Doku deshalb im Git-Ordner pflegen und von dort ins Projekt hochladen.
5. **Zwei Flask-Apps:** Änderungen nur in `app.py`; `app-2.py` ist Altbestand.

---

## 6. Änderungsverlauf (Technik)

**05.11.2026**
- Dokument-ID als Badge in „Quellen & Dokumente“ (C-008 erweitert)
- Einheitliches oranges Highlighting in Fächer, Karte und Ahnenkreis; Personenmenge mit Abblenden (C-012, Stufe 1)
- Geisterpunkte für Nicht-Ahnen auf der Karte, `/api/karte` liefert `others` (C-012, Stufe 1b)
- Personenliste am Dokument mit ◉/◌/○, Highlighting und Absprung (C-012, Stufe 2)
- Thumbnails: Transparenz-Fehler behoben (zuvor fehlten Thumbnails von RGBA-PNGs stillschweigend), PDF-Vorschau, Befehl `thumbs`, Anzeige im Stammblatt, Endpunkt `/api/thumb/<id>`

**26.09.2026**
- Chronik Erwin Hoffmann: 200 Seiten + Transkript als Dokumente importiert, 217 Personen der Nebenlinien (B-009), `person_add.py` v3
- `pagefix.py` für abfotografierte Chronik-Seiten
- Geocoding: 21 Orte außerhalb des Umkreises manuell gesetzt (B-006)

**August 2026**
- Kartenansicht mit Ahnenkreis (C-011), Fächer als Vollkreis, Fächer-Proband aus geöffneter Person (C-010)
