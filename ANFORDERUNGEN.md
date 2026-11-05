# Anforderungen Genealogie-App

Dieses Dokument beschreibt die Anforderungen an die Genealogie-App (Familienchronik Hoffmann/Broz).
Es ist das **Soll-Dokument** (Backlog + umgesetzte Anforderungen); der Ist-Zustand des Codes ist
in `python/CLAUDE.md` dokumentiert.

**Workflow:** Neue Idee → Eintrag mit Status *Idee* → Diskussion (Entscheidungen im Detail-Abschnitt
festhalten) → *Geplant* → Implementierung → *Implementiert* (mit Commit-Verweis).

**Status-Werte:** Idee · Diskutiert · Geplant · Implementiert · Verworfen

---

## Übersicht

| ID | Titel | Status | Priorität |
|----|-------|--------|-----------|
| A-001 | Normalisiertes genealogisches Datenmodell (SQLite) | Implementiert | – |
| A-002 | Zeitlich gültige Namen (Namensänderung bei Heirat) | Implementiert | – |
| A-003 | Kekule-Ahnentafel | Implementiert | – |
| A-004 | Generisches Event-Modell mit Rollenvalidierung | Implementiert | – |
| A-005 | Dokumentenverwaltung mit Integritätssicherung | Implementiert | – |
| A-006 | Konfidenz-Angaben durchgängig | Implementiert | – |
| B-001 | JSON-basierter Personen-Import/-Update (CLI) | Implementiert | – |
| B-002 | Bulk-Ahnenimport in wiederholbaren Schritten | Implementiert | – |
| B-003 | Kekule-Neuberechnung mit Diff-Report | Implementiert | – |
| B-004 | Dokumenten-Import und -Verifikation (CLI) | Implementiert | – |
| B-005 | Sichere Defaults bei allen schreibenden Scripts | Implementiert | – |
| B-006 | Geocoding der Orte-Tabelle | Implementiert | hoch |
| C-001 | Dreiteilige Web-Oberfläche | Implementiert | – |
| C-002 | Personensuche nach Name und Ort | Implementiert | – |
| C-003 | Interaktives Fächerdiagramm | Implementiert | – |
| C-004 | Stammdatenblatt | Implementiert | – |
| C-005 | Highlight-Synchronisation | Implementiert | – |
| C-006 | Person anlegen/bearbeiten im Web-UI | Implementiert | – |
| C-007 | Automatischer Kekule-Rebuild nach UI-Änderungen | Implementiert | – |
| C-008 | Dokumente aus der Web-App öffnen | Implementiert | – |
| C-009 | Konfigurierbarer App-Start | Implementiert | – |
| C-010 | Fächer-Proband aus geöffneter Person übernehmen | Implementiert | mittel |
| C-011 | Kartenansicht als Alternative zum Ahnenfächer (V1) | Implementiert | mittel |
| C-012 | Weitere Personen eines Dokuments, einheitliches Highlighting | Implementiert | mittel |
| D-001 | GEDCOM-Export mit Schutz lebender Personen | Implementiert | – |
| E-001 | Datenbank-Backups | Implementiert | – |
| E-002 | Versionsverwaltung des Codes (git + GitHub) | Implementiert | – |
| F-001 | Fehler: Einstellige Tage/Monate löschen Datumsangaben beim Speichern | Implementiert | hoch |
| F-002 | Fehler: GEDCOM-Export markiert historische Vorfahren ohne Geburtsjahr als „Living" | Implementiert | hoch |

---

## Details

### A. Datenmodell

#### A-001: Normalisiertes genealogisches Datenmodell (SQLite)
Alle Familiendaten liegen in einer einzigen SQLite-Datei (`genealogie.db`, Schema v3, WAL-Modus).
Personen, Namen, Orte, Familien, Events und Dokumente sind eigene, über N:M-Tabellen verknüpfte
Entitäten. Es gibt keine direkten Eltern-Spalten an der Person; Abstammung läuft ausschließlich über
`family`/`family_child` (inkl. `relation_type` biological/adopted/step/foster). Orte tragen
historischen und modernen Namen plus Koordinaten.

#### A-002: Zeitlich gültige Namen
Namen sind von Personen entkoppelt (`name` + `person_name`) und zeitlich begrenzt gültig
(`valid_from`/`valid_until`, `name_part` given/family/birth_name/alias). Damit ist z.B. eine
Namensänderung bei Heirat korrekt abbildbar; alle Anzeige-Helfer lösen den Familiennamen
„zum Zeitpunkt X" auf.

#### A-003: Kekule-Ahnentafel
Die Ahnentafel wird als Kekule-Nummerierung (Proband=1, Vater=2k, Mutter=2k+1) persistiert
(`ahnentafel_entry`). Da `parent_1`/`parent_2` keine Geschlechterreihenfolge garantieren,
normalisiert jede Traversierung über `person.sex`.

#### A-004: Generisches Event-Modell mit Rollenvalidierung
Lebensereignisse (birth/death/baptism/marriage/…) sind generische `event`-Zeilen mit Teilnehmern
und Rollen. Ein Trigger validiert Rollen gegen den Katalog `event_role` (z.B. groom/bride nur bei
marriage). Events können zusätzlich Familien zugeordnet werden (`family_event`).

#### A-005: Dokumentenverwaltung mit Integritätssicherung
Quelldokumente (Fotos, Urkunden, Scans …) liegen als Dateien unter `Documents/`; Metadaten,
SHA-256-Hash und ein Thumbnail (≤20 KB JPEG) liegen in der DB. Dokumente sind mit Personen
(mit Rolle subject/mentioned), Events und Familien verknüpfbar. Integrität ist per Re-Hashing
prüfbar (B-004).

#### A-006: Konfidenz-Angaben durchgängig
Nahezu jede Tabelle trägt ein `confidence`-Feld (exact/ca/estimated/unknown), das in UI
(„Datensicherheit") und GEDCOM-Export (ABT/EST/BEF) ausgewertet wird.

### B. Datenpflege (CLI)

#### B-001: JSON-basierter Personen-Import/-Update (`person_add.py`)
Personen werden über deklarative JSON-Dateien angelegt oder aktualisiert (Namen, Geburt/Tod,
Beziehungen: kind_von_family, elternteil_von, event_teilnehmer). Zwei-Phasen-Verarbeitung:
erst alle Einträge gegen die Live-DB validieren, dann alles-oder-nichts importieren.

**Erweiterung v3 (26.09.2026)**, abwärtskompatibel, nötig für den Import der Chronik Erwin Hoffmann
(217 untereinander verknüpfte neue Personen in einer Datei):
- `"ref": "kurzname"` + `"@kurzname"` als Verweis auf in derselben Datei neu angelegte Personen
  (person_id, heirat.partner_id, child_id, eltern).
- Beziehung `{"typ": "kind_von", "eltern": [...]}` – Familie wird gesucht oder angelegt.
- `heirat` als Liste (mehrere Ehen), auch ohne Datum; `typ` married/partnership/unknown
  (nur married erzeugt ein marriage-Event).
- `update` verarbeitet jetzt auch `tod` (nur falls noch kein Todesereignis) und `heirat`.
- `notizen_anhaengen` (anhängen statt ersetzen), `quelle` (→ `event.source`).
- Dubletten-Warnung in Phase 1 (gleicher Vor-/Nachname, Geburtsjahr ±2).
- Phase 2 jetzt tatsächlich alles-oder-nichts: ein Fehler bricht den ganzen Lauf ab
  (vorher: Rollback, aber Folgeeinträge liefen weiter).
- Getestet: Unit-Testfälle gegen Test-DB-Kopie; Voll-Import gegen Kopie (integrity/FK ok,
  keine doppelten Elternpaare, `rebuild_kekule --dry-run` ohne Änderungen).

#### B-002: Bulk-Ahnenimport (`import_ahnen.py`)
Initialbefüllung aus einer flachen, nach Kekule-Nummern indizierten JSON-Datei in fünf einzeln
wiederholbaren Schritten (places → persons → events → families → ahnentafel).

#### B-003: Kekule-Neuberechnung mit Diff-Report (`rebuild_kekule.py`)
Leitet die Ahnentafel rein aus `family`/`family_child` neu ab, vergleicht mit dem gespeicherten
Stand und berichtet hinzugefügt/geändert/entfernt vor dem Schreiben.

#### B-004: Dokumenten-Import und -Verifikation (`doc_import.py`)
Import mit Typ, Titel, Datum, Quelle und Verknüpfungen; automatisches Hashing und
Thumbnail-Erzeugung (Pillow optional). Subkommandos `verify` (Hash-Abgleich Datei ↔ DB) und `list`.

#### B-005: Sichere Defaults bei allen schreibenden Scripts
Alle mutierenden Scripts bieten `--dry-run`, setzen `PRAGMA foreign_keys = ON` und nutzen das
Upsert-Muster `INSERT OR IGNORE` + Read-back für Orte/Namen.

#### B-006: Geocoding der Orte-Tabelle
Voraussetzung für C-011 (Kartenansicht): Die Orte in `place` hatten ursprünglich keine
Koordinaten. Script `geocode_places.py` löst Ortsnamen per Nominatim (OpenStreetMap) auf:
`--dry-run`-Report zuerst, Rate-Limit ≥1 s/Anfrage (Nominatim-Policy), Umkreis-Bias (Default
80 km um Neunkirchen/Saar, `--near`/`--radius`/`--no-near`) bevorzugt lokal plausible Kandidaten
vor globaler Nominatim-Wichtigkeit, Länder-Bias DE (überstimmbar per `place.country_code`),
manuelle Korrektur einzelner Orte per `--manual`. Nur eindeutige Treffer werden ohne
`--write-warned` automatisch geschrieben.

Historische Schreibweisen/Mehrdeutigkeiten (ca. 15 Fälle: „Fürth" → Fürth im Ostertal,
„Kirchlingen" → Kirchlindach/Kanton Bern, „Jmsweiler"/„Jxheim" als J/I-Verwechslung alter
Schrift → Imsweiler/Ixheim, „Sulzbach/Rhaun" als Schreibfehler → Sulzbach/Rhaunen, u.a.) wurden
einzeln recherchiert und über `modern_name` korrigiert (`SQLite/fix_place_modern_names.sql` für
die sicheren Fälle, weitere per Ad-hoc-`UPDATE`). Zwei Fundstellen wurden dabei außerdem als
Dubletten erkannt und zusammengeführt (z. B. „Bubach"/„Bubach/Ostert." → ein Ortsdatensatz,
01.08.2026).

**Stand 01.08.2026:** 119 von 121 Orten haben Koordinaten. Bewusst offen gelassen (mehrdeutig,
keine eindeutige Zuordnung ohne weitere Quellen): Rosentalerhof (mehrere gleichnamige Höfe,
keine unterscheidenden Merkmale zur Saanen-Linie) und Weitsberg/Veitsberg (zu viele
Kandidaten-Orte ohne Familienbezug). Nachträglich einzeln korrigiert: Steinbach → Steinbach
(Ottweiler) statt eines ca. 20 km entfernten falschen Treffers (01.08.2026, betrifft die
Familien Neufang/Bleymehl).

**Stand 27.09.2026** (nach Import der Chronik Erwin Hoffmann, +22 Orte): `geocode_places.py` setzte
7 Orte im Umkreis automatisch; 21 außerhalb des Umkreises (u. a. Darmstadt, Frankfurt, Schöningen,
Hamburg, St. Avold, Tielt, Zabrze, Kasepää/Estland) manuell per
`SQLite/geocode_manuell_2026-09-26.sql` (6 davon nur ca., in `place.notes` vermerkt).
143 von 150 Orten haben Koordinaten; 852 von 860 Ereignissen mit Ort sind kartierbar.
Offen: Rosentalerhof, Weitsberg, Schlossberg (b. Kusel), „auf der Lanck", Granzin,
Warthegau (Region), Baltersbacherhof.

### C. Web-App (`app.py` v3)

#### C-001: Dreiteilige Web-Oberfläche
Lokale Flask-Single-Page-App: Suche + Fächerdiagramm links, Stammdatenblatt rechts.
(Vorgänger `app-2.py` mit Mehrseiten-Layout gilt als Legacy/Referenz.)

#### C-002: Personensuche nach Name und Ort
Live-Suche über `/api/search`, Treffer als anklickbare Ergebnisliste.

#### C-003: Interaktives Fächerdiagramm
Ahnen-Fächer auf `<canvas>` mit Maus-Interaktion (Hover/Klick); der Proband des Fächers ist
umstellbar, sodass jede Person Wurzel werden kann.

#### C-004: Stammdatenblatt
Detailansicht einer Person: Lebensdaten mit Konfidenz-Badge, Namen (inkl. Geburtsname), Familien,
Kinder, Events sowie Abschnitt „Quellen & Dokumente" mit verknüpften Dokumenten.

#### C-005: Highlight-Synchronisation
Die ausgewählte/gehoverte Person wird synchron in Suchliste, Fächerdiagramm und Stammdatenblatt
hervorgehoben.

#### C-006: Person anlegen/bearbeiten im Web-UI
Formular-UI mit Autocomplete für Orte (`/api/places`), Personen (`/api/persons`) und Familien
(`/api/families`) sowie Beziehungszuordnung per Radio-Gruppen. Backend (`POST/PUT /api/person`)
nutzt dieselben Helfer wie `person_add.py` (kein duplizierter Schreibpfad). Bewusste Grenze:
strukturelle Familien-Umzuordnungen bleiben SQL/CLI vorbehalten.

#### C-007: Automatischer Kekule-Rebuild nach UI-Änderungen
Nach jeder strukturellen Änderung über das Web-UI wird `rebuild_kekule.rebuild()` automatisch
ausgeführt; CLI-/SQL-Änderungen erfordern weiterhin einen manuellen Rebuild.

#### C-008: Dokumente aus der Web-App öffnen
Verknüpfte Dokumente sind im Stammdatenblatt verlinkt und werden über `/docs/<pfad>` ausgeliefert.
Seit 05.11.2026 zeigt jede Dokumentkarte die Dokument-ID als Badge „Dok <id>“ (Präfix grenzt sie
bewusst von Personen-IDs ab).

#### C-009: Konfigurierbarer App-Start
Start per CLI mit `--db`, `--docs`, `--port`, `--host`, `--proband`; Betrieb lokal
(Default 127.0.0.1:5000).

#### C-010: Fächer-Proband aus geöffneter Person übernehmen
Im Fächer-Header sitzt neben dem Probandenfeld ein Button „← aktuelle Person"
(Pull-Prinzip: Steuerung dort, wo der Effekt eintritt). Klick übernimmt die im Stammdatenblatt
geöffnete Person als Fächer-Proband und lädt den Fächer neu; ohne geöffnete Person ist der
Button deaktiviert. Entscheidung Pull statt Push: Fächer-Steuerung bleibt beisammen,
Stammdatenblatt bleibt unverändert. *Umgesetzt 31.07.2026.*

#### C-011: Kartenansicht als Alternative zum Ahnenfächer
Umschalter im Fächer-Bereich zwischen Fächer- und Kartendarstellung (Leaflet + OSM-Tiles).

**Entscheidungen aus Diskussion (31.07.2026):**
- **Datenbasis:** Ahnen des aktuellen Fächer-Probanden (Proband + Generationstiefe wirken auf
  Fächer und Karte gleichermaßen).
- **Punkte:** ein Punkt pro Geburtsort, Fläche ∝ Personenzahl (Wurzel-Skalierung; Wiebelskirchen
  allein hat 57 Geburten). Punktfarbe neutral — Generationsfarbe scheidet aus, da Orte viele
  Generationen mischen.
- **Interaktion:** Klick auf einen Ort verwandelt den Punkt in-place in den **Ahnenkreis** (s. u.);
  alle anderen Orte treten transparent zurück. Klick ins Leere schließt den Ahnenkreis wieder und
  stellt die normale Punktkarte her. Klick auf ein Segment/eine Person im Ahnenkreis lädt das
  Stammdatenblatt; Anbindung an bestehende Highlight-Synchronisation.
- **Stufen:** V1 nur Geburtsorts-Punkte + Ahnenkreis. V2 zuschaltbare Eltern-Linien (Geburtsort
  Kind → Geburtsort Elternteil), Linienfarbe nach Generationsabstand — zeigt Zuwanderung der
  Linien (z.B. Einz aus Kanton Bern, Reinshagen aus Hessen). Sterbeorte ggf. später als eigener
  Layer.
- **Verworfen:** Geburt-Tod-Linien pro Person (meist identische/benachbarte Orte, viel Clutter,
  wenig Erkenntnis).

**Ahnenkreis (Detailansicht eines Ortes, Entscheidungen aus Diskussion 01.08.2026):**
Statt eines Ahnenfächers (Halbkreis-Segmente) ein konzentrisches Ringdiagramm ("Jahresringe"):
jede Generation (Kekule-Generation = ⌊log₂(kekule_nr)⌋) ist ein Ring, die Personen dieser
Generation am angeklickten Ort sind Segmente innerhalb ihres Rings (1 Person → voller Ring,
5 Personen → 5 Tortenstücke). Alle Personen, die *nicht* am angeklickten Ort geboren wurden
(bzw. gestorben sind, s. Umschalter), sind transparent — sie treten als "Geisterringe" zurück,
sodass die Gesamtform des Kekule-Baums als Kontext sichtbar bleibt, aber der Ort im Fokus ist.
- **Ringradius = kompakt ab jüngster belegter Generation am Ort** (überarbeitet 01.08.2026,
  ersetzt frühere Entscheidung „absolute Generation ab Ring 1"): Der innerste Ring zeigt die
  jüngste Generation, die an diesem Ort überhaupt vorkommt (nicht zwingend Generation 1) — spart
  ungenutzten Leerraum bei Orten, deren früheste Nennung erst spät einsetzt (z.B. Zweibrücken:
  Gen 6/9/10 → Start bei Gen 6 statt 5 leere Rings 1–5 vor Ring 6; Wellesweiler: Gen 4/8/9/10 →
  Start bei Gen 4). Ab dem innersten Ring wird aber weiter in **echten** Generationsabständen nach
  außen gezählt — eine Lücke zwischen belegten Generationen (z.B. Ring 5–7 leer zwischen Gen 4 und
  Gen 8 bei Wellesweiler) bleibt als leerer Zwischenring sichtbar, weil sie eine echte Aussage ist
  (die Familie taucht dort mehrere Generationen lang nicht auf). Maximale Ringzahl pro Ort ergibt
  sich automatisch aus dem bestehenden Generationstiefe-Regler (Proband + Tiefe wirken auf Fächer
  und Karte gleichermaßen, s.o.) — kein zusätzlicher Cap nötig.
- **Ringfarbe = absolute Generation:** Da der Radius jetzt ortsspezifisch komprimiert ist (Ring 2
  kann an Ort A Generation 2 sein, an Ort B Generation 6), übernimmt die Farbe die
  ortsübergreifende Vergleichbarkeit — Farbskala nach absoluter Generation (hell = nah am
  Proband, dunkel = weit zurück), dieselbe Skala wie später bei den V2-Eltern-Linien. Radius zeigt
  so die kompakte Struktur eines Ortes, Farbe die tatsächliche Generation im Vergleich zur
  gesamten Karte.
- **Segmentwinkel (überarbeitet bei Umsetzung 01.08.2026):** Die ursprünglich entschiedene feste
  Kekule-Bitposition (Winkel = (kekule_nr − 2^Generation) / 2^Generation × 360°) würde bei hohen
  Generationen zu unsichtbar dünnen Splittern führen (Gen 9 hat 512 mögliche Slots) und widerspräche
  damit dem Grundprinzip „1 Person = volle Scheibe". Umgesetzter Kompromiss: Segmente innerhalb
  eines Rings teilen sich die volle Breite lokal gleichmäßig auf (1 Person = voller Ring, N Personen
  = N gleich breite Segmente), aber in der Reihenfolge nach Kekule-Parität sortiert (gerade
  Kekule-Nummer/Väterlinie zuerst im Uhrzeigersinn, ungerade/Mütterlinie danach) — Väter-/
  Mütterlinien-Häufung bleibt so als Muster erkennbar, ohne unsichtbare Segmente zu riskieren.
- **Umschalter Geburts-/Sterbeort:** bestimmt nur, welche Personen als Segmente zählen (Filter auf
  Event-Typ), ändert nichts an Ringradius-/Winkel-/Farb-Logik.
- **Geprüfte Grenzfälle (Datenstand 31.07.2026):** Wiebelskirchen (56 Personen, Gen 2–11,
  lückenlos, max. 9 Personen/Ring) und Ottweiler (46 Personen, Gen 5–11, lückenlos, max. 9/Ring)
  funktionieren gut lesbar. Neunkirchen, Wellesweiler, Zweibrücken haben Generationslücken;
  durch den kompakten Radius-Start ist der Leerraum jetzt minimiert, echte Lücken bleiben sichtbar.
- **Farbskala (entschieden 01.08.2026):** einfarbige Helligkeits-Rampe in Sepia/Bernstein
  (`hsl(35, 55%, L%)`), `L` linear interpoliert von 88 % (Gen 1, hell) bis 20 % (Gen = aktueller
  Wert des Generationstiefe-Reglers, dunkel). Bewusst einfarbig statt Regenbogen → kolorblind-sicher
  und klar unterscheidbar von der bestehenden Blau/Magenta-Vater-/Mutterlinien-Farbe im Fächer
  (`col()` in app.py) sowie vom Bernstein-Ton der Konfidenz-Badges (kein gleichzeitiges Auftreten
  im Blickfeld). Passt zusätzlich thematisch zum „Jahresringe"-Bild. Skala ist an den
  Generationstiefe-Regler gekoppelt, damit sie ortsübergreifend vergleichbar bleibt, auch wenn
  sich der Regler ändert.
- **Offen:** Skalierung/Clipping bei großem Kreisdurchmesser (bis zu 10 Ringe) am Kartenrand;
  minimale Segmentbreite bei sehr vielen Personen in einem Ring.

**Umsetzung V1 (01.08.2026):** `app.py` — neuer Endpoint `/api/karte/<pid>` (Geburts- *und*
Sterbeort-Geodaten je Ahne, Kekule/Generation, wiederverwendet `get_ancestors()`); Leaflet 1.9.4
über cdnjs eingebunden; View-Toggle Fächer/Karte im bestehenden Kopfbereich (Proband und
Generationstiefe-Regler bleiben gemeinsam genutzt); Punktkarte mit
`L.circleMarker` (Radius ∝ √Personenzahl); Klick baut den Ahnenkreis als Inline-SVG
(`buildAhnenkreisSvg`) über `L.divIcon`, andere Orte treten transparent zurück, Klick auf die
Karte schließt wieder. Geburts-/Sterbeort-Umschalter arbeitet rein clientseitig auf bereits
geladenen Daten (kein Refetch). Personen ohne Koordinate für den gewählten Modus werden wie
unbekannte Orte behandelt — sie tauchen schlicht nicht auf, keine Sonderbehandlung nötig.
Verifiziert: `py_compile`, `node --check`, Endpoint-Test gegen echte DB (207 Personen bis Gen 8,
49 Geburtsorte mit Koordinaten), `buildAhnenkreisSvg` isoliert unter Node getestet (lückenloser
Fall, Lücken-Fall, Einzelperson — keine NaN, plausible Maße).

**Fehlerbehebung (01.08.2026):** Nach erstem Browser-Test blieb die Kartenansicht leer (kein
Konsolenfehler). Ursache: `#karte-cv-wrap{display:none}` war als CSS-Regel gesetzt; der JS-Toggle
setzte nur `style.display=''`, was lediglich eine Inline-Übersteuerung entfernt und die (weiterhin
greifende) CSS-Regel gewinnen lässt. Fix: `display:none` als Inline-Attribut auf dem Element statt
als CSS-Regel, damit der Toggle in beide Richtungen greift.

**Radialer Farbverlauf bei Punkten (01.08.2026):** Die unselektierten Kartenpunkte waren zunächst
einfarbig in Akzentblau gefüllt, was farblich nicht zur Sepia-Skala des Ahnenkreises passte.
Ersetzt durch einen SVG-`radialGradient` je Ort: Zentrum = jüngste, Rand = älteste am Ort
vertretene Generation, mit derselben `genColor()`-Skala wie der Ahnenkreis. Technisch: eigener
`L.svg()`-Renderer (`karteRenderer`) für die Punktkarte, damit gezielt `<defs>` mit den
Gradienten in dessen SVG-Container eingehängt werden können (`ensureKarteDefs`,
`addPlaceGradient`); wird bei jedem `renderKarte()` neu aufgebaut. Radius bleibt an die
Personenzahl gekoppelt (√n), Farbe kodiert zusätzlich die Generationsspanne. Orte mit nur einer
Generation ergeben automatisch einen entarteten (einfarbigen) Verlauf, keine Sonderbehandlung
nötig. Verifiziert: `py_compile`, `node --check`, isolierte Node-Tests von `genColor`,
`ensureKarteDefs`/`addPlaceGradient` (korrekte Farbstops, kein Anwachsen von `<defs>` über
mehrere Render-Durchläufe) und `renderKarte()` end-to-end mit Fake-Leaflet.

**Fehlerbehebung (01.08.2026):** Beim Browser-Test blieb der Ahnenkreis an Orten mit wenigen
Vorfahren (z. B. Homburg) leer bzw. zeigte Artefakte (in Safari gar nichts, in Chrome Reste).
Ursache: `buildAhnenkreisSvg` zeichnete für Ringe mit nur einer Person bewusst einen vollen
0°→360°-Kreisbogen (kein sichtbarer Spalt). Ein SVG-`A`-Bogen mit identischem Start- und
Endpunkt hat jedoch Länge null und wird nicht gerendert. Orte mit mehreren Personen je Ring
(Ottweiler, Wiebelskirchen) waren nicht betroffen, da dort ohnehin ein kleiner Spalt (.8°)
zwischen den Segmenten existiert. Fix: dieser Spalt wird jetzt einheitlich auch bei genau einer
Person je Ring angewendet — praktisch ein Vollkreis, aber mathematisch wohldefiniert. Verifiziert
per isolierten Node-Tests von `buildAhnenkreisSvg` (n=1 im innersten Ring und in äußeren
Ringen, Regressionstest für Mehrpersonen-Ringe).

**Klick/Highlighting am Ahnenkreis (01.08.2026):** Segmente sind jetzt klickbar (`loadPerson`,
öffnet das Stammdatenblatt wie im Fächer) und tragen `data-id` statt eines bloßen `data-pid` —
Hover nutzt damit die bestehende generische `setHighlight()`-Kette (Suchtreffer,
Eltern-/Geschwister-/Kinder-Karten, Fächer), Highlight läuft also bidirektional zwischen
Stammdatenblatt und Ahnenkreis. Farblich bewusst nicht das Fächer-eigene Canvas-Amber
(`#FFB800`) übernommen, sondern die App-weite Akzentfarbe `var(--ac)` per `stroke` +
`filter:brightness()` (SVG-Äquivalent zum `outline`-Highlight der DOM-Karten) — konsistenter
mit dem Rest der App. Verifiziert: `py_compile`, `node --check`, isolierter Node-Test von
`buildAhnenkreisSvg` (korrekt generiertes `data-id`/`onclick`/`onmouseenter`/`onmouseleave`).

**Hover-Highlight + fester Marker für aktive Person (01.08.2026):** Workflow-Lücke behoben —
im nicht aufgefalteten Modus war nicht erkennbar, wo eine Person gelebt hat, und der Weg zum
Ahnenkreis am richtigen Ort war umständlich. Zwei ergänzende Mechaniken, beide auf dem
bestehenden Highlight-System aufgesetzt:
- **Hover:** `setHighlight()` hebt jetzt zusätzlich den passenden Orts-Punkt hervor (dickerer
  Rand in Akzentfarbe), sobald die Maus über eine Person zeigt (Stammdatenblatt-Karten,
  Ahnenkreis-Segmente, Suchtreffer) — reines Zeigen, kein Auto-Auffalten (würde beim schnellen
  Durchfahren mehrerer Karten nur flackern).
- **Fester Marker:** Die Person, deren Stammdatenblatt offen ist, bekommt unabhängig davon, ob
  sie Teil der aktuell geladenen Ahnen-Daten ist, einen bleibenden, pulsierenden Punkt am
  Geburts-/Sterbeort (je nach Umschalter). Klick öffnet den Ahnenkreis, falls am Ort bereits
  Ahnen-Daten vorliegen, sonst wird nur dorthin gezoomt (z. B. bei Geschwistern, Partnern,
  Nachkommen außerhalb des Ahnentafel-Datensatzes — dafür liefert `/api/person/<pid>` jetzt
  zusätzlich Geokoordinaten). Entscheidung auf Rückfrage bestätigt: soll für *jede* offene
  Person funktionieren, nicht nur für Ahnen im aktuellen Kartenumfang.
Verifiziert: `py_compile`, `node --check`, Endpoint-Test gegen echte DB, isolierter Node-Test
mit Fake-Leaflet (7 Szenarien: Hover setzen/zurücksetzen, Marker für Person im/außerhalb des
Datensatzes, fehlende Koordinaten, Todesort-Basis, Ausblenden bei offenem Ahnenkreis am selben
Ort).

**Kein Generationstiefe-Limit mehr für die Karte (01.08.2026):** Der gemeinsam mit dem
Ahnenfächer genutzte Generationstiefe-Regler brachte für die Kartenansicht keinen Vorteil —
`get_ancestors()` rekursiert ohnehin nur so tief, wie echte Eltern-Kind-Verknüpfungen
existieren, ein künstliches Limit hat dort also keine fachliche Funktion (anders als beim
Fächer, der als feste radiale Grafik lesbar bleiben muss). `/api/karte/<pid>` akzeptiert den
`gen`-Parameter weiterhin, nutzt aber ohne Angabe einen rein technischen Sicherheitsdeckel
(`GEN_CEILING=40`) statt der Regler-Vorgabe; `max_gen` in der Antwort ist nicht mehr auf 12
gedeckelt, sondern die tatsächlich tiefste vorkommende Generation (Datenstand: Gen 19,
583 Personen statt bisher Gen 8 mit Regler-Vorgabe/207 Personen). Die Sepia-Farbskala
(`renderKarte`, `openAhnenkreis`) orientiert sich jetzt an diesem `karteData.max_gen` statt an
der Reglerposition — sonst hätte „unbegrenzt" keinen sinnvollen Skalen-Anker mehr. Der Regler
(`#gen-ctrl`) wird beim Wechsel in die Kartenansicht ausgeblendet, bleibt für den Fächer
bestehen. Verifiziert: `py_compile`, `node --check`, Endpunkt-Test gegen echte DB (ohne
gen-Parameter vs. mit explizitem `gen=5`, Abwärtskompatibilität erhalten), isolierter Node-Test
(Regler-Sichtbarkeit je View, Farbskala nutzt korrekt `max_gen` statt eines absichtlich
falschen Regler-Werts).

**Ahnenfächer als voller Kreis statt Halbkreis (01.08.2026):** Der Canvas-Fächer nutzte bisher
nur den unteren Halbkreis (Proband unten am Rand verankert, Generationen wölben sich als Dom
darüber) — die obere Hälfte der Zeichenfläche blieb ungenutzt. Auf Vorschlag des Nutzers
("Ahnenfächer auch zum Ahnenkreis umbauen, dann nutzen wir den Platz besser aus") auf den
vollen Kreis umgestellt: Proband vertikal zentriert (`cy = H/2` statt `H-4`), Außenradius
symmetrisch (`min(W,H)*0.49`), Winkelbereich pro Generation `(pos/sl2)*2π` statt
`π+(pos/sl2)*π`. Logik ansonsten unverändert (feste Kekule-Bitposition als Winkel,
Vater-/Mutterlinien-Farbe über `col(k)`, Highlighting, Hit-Testing — der Winkel-Wraparound in
`faecherHit()` war bereits generisch für den vollen Kreis ausgelegt). Zusätzlich zur reinen
Bereichserweiterung nötig: die Namens-Labels je Segment würden in der oberen Kreishälfte sonst
kopfüber gerendert — Rotation wird deshalb bei Bedarf um 180° gekippt (`cos(rot)<0` → `+π`).
Verifiziert: `py_compile`, `node --check`, isolierter Node-Test mit Fake-Canvas-Context (`cy`
konstant `H/2`, Generation 1 deckt 0–360° vollständig ab, keine kopfüber gerenderten Labels).

**Feste dunkle Außenkontur für Kartenpunkte (01.08.2026):** Orte mit ausschließlich jungen
Generationen hatten auch einen hellen Rand (`color: genColor(gMax,...)` — bei kleinem `gMax`
nahe am hellen Skalenende) und gingen dadurch auf dem hellen Kartenuntergrund unter. Kontur
jetzt fest auf einen dunklen Sepia-Ton (`KARTE_STROKE = hsl(35,60%,26%)`) statt datenabhängig,
Randbreite `1` → `1.5` für mehr Präsenz. Die Füllung (radialer Gradient) bleibt unverändert die
eigentliche Generations-Information. Verifiziert: `py_compile`, `node --check`, isolierter
Node-Test (Kontur für Ort mit nur jungen und Ort mit alter Generation identisch, Füllung
weiterhin pro Ort unterschiedlich, Hover-Highlight/Reset stellt den korrekten Default-Wert
wieder her).

**Zeichenreihenfolge nach Größe (01.08.2026):** Große Punkte konnten kleinere an nahegelegenen
Orten vollständig verdecken. Orte werden vor dem Zeichnen jetzt nach Personenzahl absteigend
sortiert, sodass große Kreise zuerst (unten) und kleine zuletzt (oben) gezeichnet werden —
SVG-Malreihenfolge entspricht der Hinzufüge-Reihenfolge im gemeinsamen Renderer. Verifiziert:
`py_compile`, `node --check`, isolierter Node-Test mit absichtlich „falscher" Eingabereihenfolge
(klein/riesig/mittel in den Rohdaten) — tatsächliche Zeichenreihenfolge ist trotzdem korrekt
absteigend nach Radius. Browser-Test für alle Änderungen dieser Runde (Kartentiefe, Fächerkreis,
Außenkontur, Zeichenreihenfolge) steht noch aus.

#### C-012: Weitere Personen eines Dokuments, einheitliches Highlighting
Umgesetzt 05.11.2026 in drei Stufen:

- **Stufe 1 – einheitliches Highlighting:** Fächer, Kartenpunkte und Ahnenkreis-Segmente nutzen
  dasselbe Orange (`HL_FILL #FFB800` / `HL_STROKE #FF8800`, im CSS `--hl-fill`/`--hl-stroke`).
  Hover einer Person (`highlightPid`) färbt ohne Abblenden; eine Personenmenge (`highlightSet`,
  `setHighlightSet()`) färbt und blendet die übrigen Orte ab. Hervorgehobene Punkte werden nach
  vorn geholt, die Zeichenreihenfolge danach wiederhergestellt. Blau bleibt für die aktive Person
  (Puls-Marker, Kartenränder im Stammblatt).
- **Stufe 1b – Geisterpunkte:** `/api/karte` liefert zusätzlich `others` (alle Nicht-Ahnen mit
  Geburts- oder Sterbeort-Koordinaten). Werden solche Personen hervorgehoben, erscheinen sie
  temporär als orange gestrichelte Kontur – an einem bestehenden Ahnen-Punkt als dessen Kontur,
  sonst als eigener Punkt. Die Karte bleibt im Ruhezustand eine reine Ahnenkarte.
- **Stufe 2 – Personenliste am Dokument:** `/api/person` liefert je Dokument `others`
  (ohne die Person selbst, ohne Rolle `author`; bei Mehrfachrollen zählt subject vor mentioned;
  sortiert nach Rolle, Geburtsjahr). Der Zähler „👥 n ▸“ klappt die Liste auf und setzt das
  Mengen-Highlighting. Markierung je Person im aktuellen Bild: ◉ hervorgehoben (Ahne),
  ◌ Geisterpunkt (nur Karte), ○ nicht darstellbar. Klick springt zur Person, scrollt dort zum
  selben Dokument, lässt es kurz aufblinken und öffnet dessen Liste. Immer nur eine Liste offen;
  Zurücksetzen beim Laden einer Person, Aktualisieren der Markierungen bei Ansichts-, Proband-,
  Generations- und Basiswechsel.

Verifiziert: `py_compile`, `node --check`, Flask-Test gegen DB-Kopie (Dok 285: 35 weitere
Personen wie erwartet, keine Autoren, Person selbst nicht enthalten), isolierte Node-Tests der
Karten-Highlight-Logik (Hover, Menge, Ahnenkreis, Geisterpunkte, Personen ohne Ort).
Browser-Test durch Jochen steht aus.

### D. Export

#### D-001: GEDCOM-Export mit Schutz lebender Personen (`gedcom_export.py`)
Export der Datenbank als GEDCOM für FamilySearch/Ancestry/Gramps. Lebende Personen (kein
Sterbe-Event, geboren nach `--cutoff`) werden standardmäßig anonymisiert; `--include-living`
als bewusste Ausnahme.

### E. Betrieb

#### E-001: Datenbank-Backups
Zeitgestempelte DB-Backups über `backups/backup_genealogie.sh`; WAL-Artefakte werden per
Checkpoint aufgeräumt.

#### E-002: Versionsverwaltung des Codes (git + GitHub)
Code, Schema und JSON-Importdateien sind in git versioniert (Repo im Genealogie-Ordner,
privates Remote `github.com/JochenBroz/genealogie`). DB, Dokumente und Backups sind bewusst
ausgeschlossen (`.gitignore`). *Umgesetzt Juli 2026.*

### F. Fehlerbehebungen

#### F-001: Einstellige Tage/Monate löschen Datumsangaben beim Speichern
**Symptom:** Im Bearbeiten-Dialog werden Tag/Monat ohne führende Null angezeigt (z.B. Tag `3`,
Monat `5`). Beim Speichern gehen Tag und Monat verloren; zusätzlich wird die Konfidenz still von
`exact` auf `estimated` herabgestuft. Bereits „Dialog öffnen → unverändert speichern" zerstört Daten.

**Ursache (verifiziert 31.07.2026):**
1. Formular-Befüllung ohne Padding: DB-Integer 3/5 → Felder `"3"`/`"5"` (app.py:862).
2. Datum wird als `"1997-5-3"` zusammengesetzt (app.py:1104, analog 1108 Tod, 1134 Heirat).
3. `person_add.parse_date` verlangt strikt `YYYY-MM-DD` mit `\d{2}` (person_add.py:33) →
   Fallback liefert nur das Jahr mit `confidence='estimated'`.
4. Update überschreibt `birth_month`/`birth_day` mit `None` (app.py:355–359).

**Betroffen:** Geburts-, Sterbe- und Heiratsdatum; sowohl Bearbeiten (PUT) als auch Neuanlage (POST).

**Umsetzung (31.07.2026):**
- Backend: `parse_date` akzeptiert einstellige Monate/Tage (`\d{1,2}`) — schützt auch CLI-JSON-Importe.
- Frontend: `pad2`/`joinDate`-Helfer; Padding beim Formular-Befüllen und beim Datum-Zusammenbau
  (Geburt, Tod, Heirat).
- Neu: Datums-Validierung vor dem Speichern (Tag ohne Monat, Monat ohne Jahr, Bereiche 1–12/1–31)
  mit Fehlermeldung statt stillem Datenverlust.
- Verifiziert per parse_date-Testfällen, `node --check` des Inline-JS und End-to-End-PUT gegen
  Test-DB-Kopie (Monat/Tag/Konfidenz bleiben erhalten).

#### F-002: GEDCOM-Export markiert historische Vorfahren ohne Geburtsjahr als „Living"
**Symptom:** `find_living()` (`gedcom_export.py`) behandelte fehlendes Geburtsjahr faktisch wie
„vermutlich noch am Leben" — bei einer Ahnenforschungs-DB meist das Gegenteil: ein historischer
Vorfahre, dessen genaues Geburtsjahr nur nicht überliefert ist. Der Docstring beschrieb das
korrekte Kriterium („nicht in der historischen Ahnentafel") bereits, es war aber nie
implementiert.

**Ausmaß (verifiziert 01.08.2026 an echter DB):** 226 von 624 Personen wurden als „Living"
anonymisiert (Name/Daten durch „Living" ersetzt), davon 210 einzig weil kein Geburtsjahr
vorlag. 182 davon (87 %) haben eine Kekule-Nummer ab Generation 5 aufwärts (bis Generation 19)
— zweifelsfrei Blutsvorfahren, die unmöglich noch leben können.

**Umsetzung (01.08.2026):** `find_living()` bezieht jetzt die Kekule-Generation aus
`ahnentafel_entry` mit ein (`load_kekule_generations()`). Ab `MIN_LIVING_GENERATION = 4`
(Ururgroßeltern — selbst im Extremfall mit nur 15 Jahren Generationsabstand über vier
Generationen hinweg mindestens 60 Jahre vor dem Probanden geboren, real deutlich mehr) gilt
eine Person unabhängig vom fehlenden Geburtsjahr als nicht mehr lebend.

**Ergebnis:** 226 → 44 als „Living" markiert. Stichprobe bestätigt: tatsächlich junge/lebende
Personen (z. B. *1976, *2009, *2014, *1947) bleiben unverändert geschützt. Verifiziert per
Vorher/Nachher-Vergleich an echter DB (read-only) und vollem Export gegen Testkopie
(624 Personen, 326 Familien).

**Separat notiert, nicht Teil dieses Fixes:** Ein vorbestehender NOTE/CONT-Formatierungsfehler
betrifft eine einzelne Person mit mehrzeiliger Notiz (`ged_line()` behandelt eingebettete
Zeilenumbrüche nicht als CONT-Fortsetzung) — durch Codepfad-Analyse bestätigt unabhängig von
diesem Fix (betroffene Person hatte schon vorher ein Geburtsjahr < Cutoff und war nie „Living").

---

## Backlog

| ID | Titel | Status | Priorität |
|----|-------|--------|-----------|
| B-007 | Safari-Performance beim Ahnenfächer bei hoher Generationstiefe | Geplant | niedrig |
| B-008 | Mögliche Ortsdoublette Blumental/Blumenthal klären | Erledigt (01.08.2026) | niedrig |
| B-009 | Seiten der Chronik Erwin Hoffmann als Dokumente importieren | Implementiert (26.09.2026) | mittel |
| B-010 | Sammel-Ereignisse (z. B. Goldene Hochzeit 26.01.1928) mit Teilnehmern | Idee | niedrig |
| B-011 | Offene Diskrepanzen aus der Chronik klären (Kekulé 13, 21) | Idee | niedrig |

### B-007: Safari-Performance beim Ahnenfächer bei hoher Generationstiefe
Beobachtet 01.08.2026: Bei Generationstiefe 12 (bis zu 4096 Canvas-Pfade pro Redraw in
`drawFaecher()`) bleibt Chrome flüssig, Safari zeigt Performance-Probleme. Die Kartenansicht
(C-011) ist davon nicht betroffen — dort skaliert die Zeichenlast nicht mit der
Generationstiefe (ein SVG-Punkt pro Ort, der Ahnenkreis selbst bleibt klein). Nutzer arbeitet
vorerst mit Chrome weiter, daher niedrige Priorität. Mögliche spätere Ansätze: Redraw-Frequenz
drosseln, nur sichtbaren Ausschnitt zeichnen, oder ab hoher Generationstiefe auf die
Kartendarstellung verweisen.

### B-008: Mögliche Ortsdoublette Blumental/Blumenthal klären
Beobachtet 01.08.2026 bei Bereinigung von Orts-Doubletten (place-Tabelle). Zwei Einträge:
`place.id=10` „Blumental" (Geburt Heinrich Müller, *1622, event_id=733) und `place.id=11`
„Blumenthal" (Geburt Barbara Müller, *1658, Tochter von Heinrich, event_id=680) — beide Quelle
„Ahnentafel JSON". Anders als bei Niederlinxweiler/Schiffweiler/St. Johann/Kindenheim lässt sich
hier über Websuche keine eindeutige Identifizierung als derselbe Ort treffen: „Blumenthal" ist
einer der häufigsten Ortsnamen in Deutschland. Die in der DB hinterlegten Koordinaten liegen
~500 km auseinander (ID 10: 51.13/14.40, Oberlausitz/Sachsen; ID 11: 54.23/10.00, Raum Kiel)
und wirken wie unzuverlässig automatisch zugeordnet. Vater und Tochter könnten am selben Ort
geboren sein (Familie nicht umgezogen) oder es handelt sich um zwei verschiedene Orte. Klärung
erfordert Einsicht in die Originalquelle/das Kirchenbuch hinter dem Ahnentafel-JSON-Import.
Niedrige Priorität, da keine der beiden Personen in der Hauptlinie zentral ist.

**Erledigt (01.08.2026):** Notiz des Großvaters gefunden: Barbara Müller „aus Blumenthal in
Schleiderthal in den Niederlanden (auch Eifel)". Recherche bestätigt: Blumenthal, Ortsteil von
Hellenthal (Kreis Euskirchen, Eifel), ersturkundlich 1282, gehörte zur Herrschaft
Schleiden/Reifferscheid — passt zu „Schleiderthal". `place.id=10` und `id=11` zu einem Eintrag
(`id=11`, historical_name „Blumenthal", modern_name „Blumenthal (Hellenthal)") zusammengeführt;
die bisherigen (offensichtlich falsch automatisch geokodierten) Koordinaten durch Näherungswert
für Hellenthal ersetzt. Ortsteil-genaue Koordinaten noch offen, aber nicht mehr blockierend.

---

*Letzte Aktualisierung: 01.08.2026*

### B-009: Seiten der Chronik Erwin Hoffmann als Dokumente importieren
Stand 26.09.2026: 200 Fotos der Schreibmaschinen-Chronik von Erwin Hoffmann (4) liegen
aufbereitet in `toImport/bearbeitet/Seite_NNN.jpg` (Aufbereitung: `python/pagefix.py`),
Transkript in `toImport/bearbeitet/transkript.md`. Die daraus importierten Personen/Ereignisse
(JSON `JSON/2026-09-26_chronik_erwin_hoffmann.json`) verweisen per `event.source` auf die
Bildnummer. Idee: Seiten per `doc_import.py` als `scan` nach
`Documents/scans/chronik_erwin_hoffmann/` übernehmen und mit den genannten Personen verknüpfen.
**Umgesetzt 26.09.2026:** 200 Seiten als Dokumente id 91–290 unter
`Documents/scans/chronik_erwin_hoffmann/Chronik_EH_Bild_NNN.jpg` (doc_type scan, Kurrentbrief
167–170 als letter, Zeitungsseiten als newspaper), Beschreibung = Transkript der Seite;
858 Personen-Verknüpfungen (subject = abgebildet/behandelt, mentioned = Quelle eines importierten
Datums, author = Erwin Hoffmann auf jeder Seite); Transkript selbst als Dokument id 291.
Zuordnungsplan `JSON/2026-09-26_chronik_dokumente_plan.json`, Skripte und Abgleich-Bericht in
`JSON/chronik_erwin_hoffmann_2026-09-26/`. `doc_import.py verify`: alle neuen Dateien OK.
Die Kamera-Originale (toImport, 3,5 GB) wurden danach auf Wunsch gelöscht.
Anschließend (26.09.2026) alle 200 Seiten auf max. 3000 px Kantenlänge verkleinert (JPEG q88,
792 MB → 207 MB; Lesbarkeit der Schreibmaschinenschrift geprüft). Wegen des Triggers
`trg_document_hash_immutable` wurden die Dokumente dabei gelöscht und mit gleicher id, gleichen
Metadaten und Personen-Verknüpfungen neu angelegt (neuer Hash, Größe, Thumbnail).
Offen: Ein Blatt fehlt in der Fotoserie (zwischen Bild 170 und 171, Anfang Katharina Schild
verh. Zeiger mit ihren Lebensdaten); die Chronik geht nach Bild 200 weiter (Originalseite 21 ff.,
Peter Reuter (22) u. a.).

### B-010: Sammel-Ereignisse mit Teilnehmern
Die Chronik enthält eine vollständige Teilnehmerliste der Goldenen Hochzeit Johann Schild (18) ×
Katharina Keßler (19) am 26.01.1928 (Bilder 193–195, 39 benannte Personen). Abbildbar als
`event_type='other'` mit Rolle `participant`; `person_add.py` kann solche Ereignisse noch nicht
anlegen.

### B-011: Offene Diskrepanzen aus der Chronik klären
Beim Abgleich am 26.09.2026 entschieden: Keßler (19) Geburtsjahr 1864→1856 korrigiert, Sterbeort
Mina Schild (9) → Neunkirchen korrigiert (`SQLite/korrektur_chronik_2026-09-26.sql`). Bewusst
**nicht** geändert, nur in `person.notes` vermerkt: Kekulé 21 Vorname Katharina (DB) vs.
Margaretha (Chronik); Kekulé 13 Geburt 14.12.1889 Krenzlin (DB) vs. 21.12.1889 Grenzlin-Hütte
(Chronik); außerdem Luise Reuter (11) Todesjahr 1970/1971 und Heirat 12×13 15.08. vs. 15.10.1914.
Klärung nur über Primärquellen (Kirchenbuch/Standesamt).
