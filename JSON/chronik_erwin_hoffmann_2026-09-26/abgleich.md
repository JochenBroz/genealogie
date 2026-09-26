# Abgleich Chronik Erwin Hoffmann ↔ genealogie.db

Stand 26.09.2026 · Backup: `backups/genealogie_20260926_210134_vor_import_chronik_grossvater.db` (byte-identisch, integrity ok)

## 1. Ergebnis in Kürze

Die direkte Ahnenlinie (Kekulé 1–45) ist in der DB bereits vollständig und stimmt mit der Chronik weitgehend überein.
Neu aus der Chronik sind vor allem die **Nebenlinien**: Geschwister der Ahnen samt Ehepartnern, Kindern und Enkeln.

| | vorher | nachher (Testlauf) |
|---|---:|---:|
| Personen | 686 | 903 (+217) |
| Familien | 354 | 436 (+82) |
| Ereignisse | 852 | 1110 (+258) |
| Orte | 128 | 150 (+22) |
| Ahnentafel-Einträge | 575 | 575 (unverändert) |

Testlauf gegen eine Kopie der DB: `integrity_check` ok, keine Fremdschlüssel-Fehler, keine doppelten Elternpaare.
Kinderzahlen passen zur Chronik: Schild (18+19) 12 Kinder, Hoffmann (16+17) 9, Neufang (20+21) 13.

## 2. Was der Import macht (`chronik_import.json`, 231 Einträge)

**14 Updates an Ahnen – nur anhängen, nichts überschreiben:**
- Berufe und Lebensdaten werden an `person.notes` **angehängt** (Nr. 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20).
- Die bestehende Notiz bei Erwin (4), mit NSDAP-Primärquelle, bleibt erhalten; die Chronik-Zusammenfassung kommt darunter.
- Die Ehe Karl Kuckfitz (6) × Ruth Commerçon (7) bekommt das Heiratsereignis **31.08.1940 Neunkirchen**. Die Familie 2 war bisher `unknown` und wird dadurch `married`.

**217 neue Personen**, gruppiert:

| Linie | Inhalt |
|---|---|
| Hoffmann (8) | Bruder Günther († 14.08.1914, ½ Jahr), 2. Ehemann von Mina Schild: Philipp Möll |
| Kuckfitz (12+13) | Erna „Wally“, Willi, Helga (verh. Jakobs), Walter + Familien |
| Commerçon (14+15) | Else, Georg Samuel, Inge (Journaux, Fougères), Margot, Dieter + Ehepartner |
| Hoffmann (16+17) | Berta (Volz), Richard, Emma (Mohr), Anna (Burck), Robert (Schöningen), Otto, Ida (Morbach), Max (Frankfurt) + Nachkommen |
| Schild (18+19) | alle 11 Geschwister von Mina, inkl. der früh verstorbenen, + Zeiger-, Müller-, Willie-, Ulrich-/Schön-Nachkommen |
| Schild (36+37) | Jakob „Ecker-Onkel“, Elise Frank + Kinder (aus der Liste zur Goldenen Hochzeit) |
| Neufang (10+11) | Alfred, Frieda (Michel/Engels), Hermann jun. († 1941 Kasepää) + Nachkommen |
| Neufang (20+21) | alle 12 Geschwister von Hermann (10) + Merchweiler-, St. Avold-, Wellesweiler-Linien |

Jedes neue Ereignis trägt als `source` „Chronik Erwin Hoffmann (Typoskript), Bild NNN“.
Unsicherheiten stehen in den Personen-Notizen, z. B. „Zuordnung unsicher“ oder „Tag überschrieben“.

**Namenskonvention:** Verheiratete Frauen stehen mit Ehename als Nachname und Mädchenname als `geburtsname`, wie bei den bestehenden Nebenlinien (z. B. „Lydia Vogel geb. Broz“).

**Bewusst nicht importiert:**
- Personen ohne Namen, z. B. „2 Kinder“ oder „ein Sohn“
- Gäste der Goldenen Hochzeit ohne Verwandtschaft (Pfarrer Wagner, Peter Rein)
- Trauzeugen von 1915
- Fotos ohne Namen (Bild 042 „Gerd Hoffmann mit Familie“, Bilder 043/044)

## 3. Widersprüche Chronik ↔ DB – bitte entscheiden (nicht im Import enthalten)

| # | Person | DB | Chronik | Einschätzung |
|---|---|---|---|---|
| 1 | Katharina Keßler (19) | * 23.10.**1864** | * 23.10.**1856** (Bild 155) | Mit 1864 wäre sie bei der Heirat am 26.01.1878 erst 13 gewesen. Das Foto „im 68. Lebensjahr“ passt zu 1856. **→ DB korrigieren auf 1856** |
| 2 | Kekulé 21 | **Katharina** Mäsch | **Margaretha** Mäsch (Bild 196). Der Vater heißt dort Johann „Mesch (!)“ | Vorname in einer Primärquelle prüfen; ggf. als Alias ergänzen |
| 3 | Alma Buseke (13) | * **14.12.**1889 **Krenzlin** | * **21.12.**1889 **Grenzlin-Hütte** (Bild 094) | Quelle der DB-Angabe prüfen |
| 4 | Mina Schild (9) | † 17.04.1941 **Wiebelskirchen** | † 17.04.1941 **Neunkirchen, Ev. Krankenhaus** (Bild 061) | Die Chronik ist konkreter. **→ Sterbeort auf Neunkirchen ändern?** |
| 5 | Luise Reuter (11) | † 11.01.**1970** | Bild 070: 11.1.**1971**; Bild 071: „im Jahre **1970**“ | Die Chronik widerspricht sich selbst; DB lassen |
| 6 | Ehe Paul Bruno Kuckfitz × Alma Buseke | 15.**08**.1914 (Nothochzeit Mobilmachung) | handschriftlich „oo 15.**10**.1914“ (Bild 094) | Die DB-Notiz (Mobilmachung) spricht für August; DB lassen |
| 7 | Karl Kuckfitz (6) | * 11.01.1914 | Eltern heiraten 1914, Karl davor geboren | nur Hinweis, kein Handlungsbedarf |

## 4. Offene Punkte für später

- **Chronik-Seiten als Dokumente** (`doc_import.py`): Die 200 bearbeiteten Bilder könnten unter `Documents/scans/chronik_erwin_hoffmann/` abgelegt und jeweils mit den genannten Personen verknüpft werden. Das wäre ein eigener Schritt.
- **Goldene Hochzeit 26.01.1928** (Bilder 193–195): 39 benannte Teilnehmer. Das Ereignis könnte als `other` mit Rolle `participant` angelegt werden. `person_add.py` kann das noch nicht.
- **Fehlendes Blatt** zwischen Bild 170 und 171 (Anfang Katharina Schild verh. Zeiger, mit ihren Geburtsdaten) und **Fortsetzung** nach Bild 200 (Originalseite 21 ff., Peter Reuter (22) u. a.).

## 5. Technik: `person_add.py` v3

Für 217 miteinander verknüpfte neue Personen reichte v2 nicht aus. Eine neue Person konnte nicht auf eine andere neue Person derselben Datei verweisen, und `update` verarbeitete weder Heirat noch Tod. v3 ist **abwärtskompatibel** und bringt:
- `"ref"` / `"@kurzname"` als Verweis auf Personen, die in derselben Datei neu angelegt werden
- `{"typ": "kind_von", "eltern": [...]}`: die Familie wird gesucht oder angelegt
- `heirat` als Liste (mehrere Ehen), auch ohne Datum; `typ`: married, partnership oder unknown
- `update` verarbeitet jetzt auch `tod` (nur wenn noch keiner existiert) und `heirat`
- `notizen_anhaengen` (anhängen statt ersetzen) und `quelle` (für `event.source`)
- Warnung vor möglichen Dubletten in Phase 1. Die drei Treffer sind Fehlalarme: Hans Schild † 1646, Jakob Schild * 1783, Hermann Neufang sen./jun.
- Phase 2 ist jetzt wirklich alles oder nichts: Ein Fehler bricht den gesamten Lauf ab. Bisher liefen nach einem Rollback die übrigen Einträge weiter.

## 6. Ablauf nach Freigabe

```bash
cd Genealogie
cp toImport/bearbeitet/import/person_add.py python/person_add.py
python3 python/person_add.py toImport/bearbeitet/import/chronik_import.json --db genealogie.db --dry-run
python3 python/person_add.py toImport/bearbeitet/import/chronik_import.json --db genealogie.db
python3 python/rebuild_kekule.py --db genealogie.db --proband 1 --dry-run   # erwartet: keine Änderungen
```
Danach die Korrekturen aus Abschnitt 3 nach deiner Entscheidung einspielen, ANFORDERUNGEN.md ergänzen und committen.
